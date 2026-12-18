"""Streamlit UI for MediExplain AI (educational lab report explainer)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import httpx
import streamlit as st

from src.config import flush_langfuse, get_settings, make_run_config
from src.guardrails import check_input
from src.prompts import DISCLAIMER_TEXT
from src.rag.retriever import stream_question, stream_report
from src.schemas import CitationSource, Marker, PipelineResult

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "data" / "samples"

RANGE_SOURCE_LABELS = {
    "report": "Report range",
    "medlineplus": "Recommended level (MedlinePlus), not a lab reference range",
    "none": "None",
}


def format_range_source(source: str) -> str:
    """Return human-readable range source label."""
    return RANGE_SOURCE_LABELS.get(source, "None")


def summarize_markers(markers: list[Marker]) -> dict[str, int]:
    """Return counts of total, normal, high, low, and unknown markers."""
    counts = {"total": len(markers), "normal": 0, "high": 0, "low": 0, "unknown": 0}
    for m in markers:
        flag = (m.flag or "unknown").lower()
        if flag in {"normal", "high", "low"}:
            counts[flag] += 1
        else:
            counts["unknown"] += 1
    return counts


def build_markdown_summary(result: PipelineResult) -> str:
    """Render a downloadable Markdown summary of classified markers and cited explanations."""
    lines = [
        "# MediExplain AI — Educational Lab Report Summary",
        "",
        f"> **Disclaimer:** {result.disclaimer or DISCLAIMER_TEXT}",
        "",
    ]
    if result.refusal:
        lines.extend(["## Safety Notice", "", result.refusal, ""])
        return "\n".join(lines)

    if result.markers:
        counts = summarize_markers(result.markers)
        lines.extend(
            [
                "## Summary Counts",
                "",
                f"- **Total:** {counts['total']} | **Normal:** {counts['normal']} | **High:** {counts['high']} | **Low:** {counts['low']} | **Unknown:** {counts['unknown']}",
                "",
                "## Classified Markers",
                "",
                "| Marker | Value | Unit | Report Range | Range Source | Flag | Issues |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for m in result.markers:
            issues_str = ", ".join(m.issues) if m.issues else "-"
            lines.append(
                f"| {m.name} | {m.value_text or '-'} | {m.unit or '-'} | {m.reference_text or '-'} | {format_range_source(m.range_source)} | {m.flag or 'unknown'} | {issues_str} |"
            )
        lines.append("")

    if result.explanations:
        lines.extend(["## Educational Explanations", ""])
        for item in result.explanations:
            flag_txt = f" ({item.flag}; {format_range_source(item.range_source)})" if item.flag else ""
            lines.append(f"### {item.target}{flag_txt}")
            lines.append("")
            lines.append(item.text)
            if item.citations:
                lines.append("")
                lines.append("**MedlinePlus Sources:**")
                for cite in item.citations:
                    lines.append(f"- [{cite.label}] [{cite.title}]({cite.url})")
            lines.append("")

    return "\n".join(lines)


def marker_rows_for_table(markers: list[Marker]) -> list[dict[str, Any]]:
    """Format classified markers for display in Streamlit."""
    return [
        {
            "Name": m.name,
            "Value": m.value_text or "-",
            "Unit": m.unit or "-",
            "Range": m.reference_text or "-",
            "Range source": format_range_source(m.range_source),
            "Flag": m.flag or "unknown",
            "Issues": ", ".join(m.issues) if m.issues else "-",
        }
        for m in markers
    ]


def check_ollama_ready() -> tuple[bool, str]:
    """Return (ready, guidance_message) for the local Ollama server and models."""
    settings = get_settings()
    try:
        resp = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3.0)
        resp.raise_for_status()
        available = {m.get("name", "") for m in resp.json().get("models", [])}
        for model in (settings.ollama_model, settings.ollama_embed_model):
            if model not in available and f"{model}:latest" not in available:
                return False, f"Missing Ollama model `{model}`. Run: `ollama pull {model}`"
        return True, ""
    except Exception:
        return False, "Ollama server is not reachable. Start it in a terminal with: `ollama serve`"


def _init_session_state() -> None:
    if "session_id" not in st.session_state:
        st.session_state.session_id = f"ui-{uuid.uuid4().hex[:12]}"
    if "report_markers" not in st.session_state:
        st.session_state.report_markers = []
    if "report_result" not in st.session_state:
        st.session_state.report_result = None
    if "question_result" not in st.session_state:
        st.session_state.question_result = None


def _reset_analysis() -> None:
    st.session_state.report_markers = []
    st.session_state.report_result = None
    st.session_state.question_result = None


def _render_summary_cards(markers: list[Marker]) -> None:
    counts = summarize_markers(markers)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total", counts["total"])
    c2.metric("Normal", counts["normal"])
    c3.metric("High", counts["high"])
    c4.metric("Low", counts["low"])
    c5.metric("Unknown", counts["unknown"])


def _render_rag_evidence_panel(result: PipelineResult) -> None:
    seen: dict[str, CitationSource] = {}
    for item in result.explanations:
        for cite in item.citations:
            if cite.url and cite.url not in seen:
                seen[cite.url] = cite
    if not seen:
        return
    with st.expander("MedlinePlus RAG Evidence (Official Sources)", expanded=True):
        st.caption("Reference sources retrieved from local MedlinePlus index (separate from uploaded report values).")
        for cite in seen.values():
            st.markdown(f"- **{cite.title}** — [{cite.url}]({cite.url})")


def _render_result_cards(result: PipelineResult) -> None:
    if result.refusal:
        st.warning(result.refusal)
        return
    if result.issues:
        st.info("Report issues / uncertain values: " + ", ".join(result.issues))
    for item in result.explanations:
        header = f"**{item.target}**"
        if item.flag:
            header += f" — `{item.flag}` ({format_range_source(item.range_source)})"
        with st.container(border=True):
            st.markdown(header)
            st.write(item.text)
            if item.citations:
                with st.expander("Sources", expanded=True):
                    for cite in item.citations:
                        st.markdown(f"- **[{cite.label}]** [{cite.title}]({cite.url})")
    _render_rag_evidence_panel(result)


def main() -> None:
    st.set_page_config(page_title="MediExplain AI", page_icon="🩺", layout="wide")
    _init_session_state()

    st.title("MediExplain AI")
    st.caption("Local-first, guardrailed educational lab report explainer (CBC & Lipid panels, MedlinePlus-grounded).")
    st.warning(DISCLAIMER_TEXT)

    with st.sidebar:
        st.header("Optional Context")
        age_input = st.number_input("Age (optional, 0 = not specified)", min_value=0, max_value=120, value=0, step=1)
        age = int(age_input) if age_input > 0 else None
        sex_choice = st.selectbox("Sex (optional)", ["Not specified", "Male", "Female"])
        sex = sex_choice.lower() if sex_choice in {"Male", "Female"} else None
        st.divider()
        st.info("No-diagnosis policy: MediExplain AI never diagnoses conditions or recommends medications or dosages.")
        st.caption("Limits: PDF up to 5 MB and 5 pages, processed strictly in memory.")

    col_report, col_question = st.columns([3, 2])

    with col_report:
        st.subheader("Lab Report Analysis")
        uploaded = st.file_uploader(
            "Upload a PDF lab report (in-memory only; app limit: max 5 MB / 5 pages)",
            type=["pdf"],
        )
        sample_files = sorted(SAMPLES_DIR.glob("*.pdf")) if SAMPLES_DIR.exists() else []
        sample_labels = ["None"] + [f"SYNTHETIC: {p.name}" for p in sample_files]
        selected_sample = st.selectbox("Or choose a SYNTHETIC sample report", sample_labels)

        if st.button("Analyze", type="primary"):
            pdf_bytes: bytes | None = None
            if uploaded is not None:
                pdf_bytes = uploaded.getvalue()
            elif selected_sample != "None":
                fname = selected_sample.replace("SYNTHETIC: ", "", 1)
                pdf_bytes = (SAMPLES_DIR / fname).read_bytes()

            if pdf_bytes is None:
                st.error("Please upload a PDF or select a SYNTHETIC sample first.")
            else:
                ready, err_msg = check_ollama_ready()
                if not ready:
                    st.error(err_msg)
                else:
                    cfg = make_run_config(
                        session_id=st.session_state.session_id,
                        tags=["mediexplain", "rag", "env:dev", "report"],
                        run_name="ui_report",
                    )
                    status_placeholder = st.empty()
                    cards_placeholder = st.empty()
                    table_placeholder = st.empty()
                    with st.status("Running MediExplain pipeline...", expanded=True) as status:
                        try:
                            final_res: PipelineResult | None = None
                            for update in stream_report(pdf_bytes, age=age, sex=sex, config=cfg):
                                for node_name, payload in update.items():
                                    status.write(f"Completed `{node_name}`")
                                    if node_name == "classify" and isinstance(payload, dict) and payload.get("markers"):
                                        st.session_state.report_markers = payload["markers"]
                                        status_placeholder.info(
                                            "Status: **Preliminary** — markers classified; retrieving MedlinePlus evidence & generating explanations..."
                                        )
                                        with cards_placeholder.container():
                                            _render_summary_cards(st.session_state.report_markers)
                                        table_placeholder.dataframe(
                                            marker_rows_for_table(st.session_state.report_markers),
                                            use_container_width=True,
                                        )
                                    if isinstance(payload, dict) and payload.get("result") is not None:
                                        final_res = payload["result"]
                            if final_res is not None:
                                st.session_state.report_result = final_res
                                st.session_state.report_markers = final_res.markers
                                status_placeholder.empty()
                                cards_placeholder.empty()
                                table_placeholder.empty()
                            flush_langfuse()
                            status.update(label="Analysis complete", state="complete")
                        except ValueError as exc:
                            status.update(label="Invalid PDF", state="error")
                            st.error(f"Invalid PDF: {exc}")

        if st.session_state.report_result is not None:
            st.success("Status: **Verified** — Step 1 extraction grounded, deterministically classified, and safety-checked.")
        if st.session_state.report_markers:
            _render_summary_cards(st.session_state.report_markers)
            st.dataframe(marker_rows_for_table(st.session_state.report_markers), use_container_width=True)
        if st.session_state.report_result is not None:
            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                st.download_button(
                    "Download Markdown Summary",
                    data=build_markdown_summary(st.session_state.report_result),
                    file_name="mediexplain_summary.md",
                    mime="text/markdown",
                )
            with dl_col2:
                st.download_button(
                    "Download JSON Summary",
                    data=st.session_state.report_result.model_dump_json(indent=2),
                    file_name="mediexplain_summary.json",
                    mime="application/json",
                )
            _render_result_cards(st.session_state.report_result)

    with col_question:
        st.subheader("Ask a Question")
        question_text = st.text_input("Ask an educational question about a blood marker")
        if st.button("Ask"):
            if not question_text.strip():
                st.error("Please enter a question.")
            else:
                ready, err_msg = check_ollama_ready()
                if not ready:
                    st.error(err_msg)
                else:
                    intent_pre = check_input(question_text)
                    tags = ["mediexplain", "rag", "env:dev", "question"]
                    if intent_pre.intent != "explain":
                        tags.append("safety_refusal")
                    cfg = make_run_config(
                        session_id=st.session_state.session_id,
                        tags=tags,
                        run_name="ui_question",
                    )
                    with st.spinner("Searching MedlinePlus and generating explanation..."):
                        final_q: PipelineResult | None = None
                        for update in stream_question(question_text, age=age, sex=sex, config=cfg):
                            for payload in update.values():
                                if isinstance(payload, dict) and payload.get("result") is not None:
                                    final_q = payload["result"]
                        if final_q is not None:
                            st.session_state.question_result = final_q
                        flush_langfuse()

        if st.session_state.question_result is not None:
            _render_result_cards(st.session_state.question_result)

    st.divider()
    if st.button("Reset / New Analysis"):
        _reset_analysis()
        st.rerun()


if __name__ == "__main__":
    main()
