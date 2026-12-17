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
from src.schemas import Marker, PipelineResult

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "data" / "samples"

RANGE_SOURCE_LABELS = {
    "report": "Report range",
    "medlineplus": "Recommended level (MedlinePlus), not a lab reference range",
    "none": "None",
}


def format_range_source(source: str) -> str:
    """Return human-readable range source label."""
    return RANGE_SOURCE_LABELS.get(source, "None")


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


def _render_result_cards(result: PipelineResult) -> None:
    if result.refusal:
        st.warning(result.refusal)
        return
    if result.issues:
        st.info("Report issues: " + ", ".join(result.issues))
    for item in result.explanations:
        header = f"**{item.target}**"
        if item.flag:
            header += f" — `{item.flag}` ({format_range_source(item.range_source)})"
        with st.container(border=True):
            st.markdown(header)
            st.write(item.text)
            if item.citations:
                with st.expander("Sources"):
                    for cite in item.citations:
                        st.markdown(f"- **[{cite.label}]** [{cite.title}]({cite.url})")


def main() -> None:
    st.set_page_config(page_title="MediExplain AI", layout="wide")
    _init_session_state()

    st.title("MediExplain AI")
    st.warning(DISCLAIMER_TEXT)

    with st.sidebar:
        st.header("Optional Context")
        age_input = st.number_input("Age (optional, 0 = not specified)", min_value=0, max_value=120, value=0, step=1)
        age = int(age_input) if age_input > 0 else None
        sex_choice = st.selectbox("Sex (optional)", ["Not specified", "Male", "Female"])
        sex = sex_choice.lower() if sex_choice in {"Male", "Female"} else None

    col_report, col_question = st.columns([3, 2])

    with col_report:
        st.subheader("Lab Report Analysis")
        uploaded = st.file_uploader("Upload a PDF lab report (in-memory only, max 5 MB / 5 pages)", type=["pdf"])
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
                    table_placeholder = st.empty()
                    with st.status("Running MediExplain pipeline...", expanded=True) as status:
                        try:
                            final_res: PipelineResult | None = None
                            for update in stream_report(pdf_bytes, age=age, sex=sex, config=cfg):
                                for node_name, payload in update.items():
                                    status.write(f"Completed `{node_name}`")
                                    if node_name == "classify" and isinstance(payload, dict) and payload.get("markers"):
                                        st.session_state.report_markers = payload["markers"]
                                        table_placeholder.dataframe(
                                            marker_rows_for_table(st.session_state.report_markers),
                                            use_container_width=True,
                                        )
                                    if isinstance(payload, dict) and payload.get("result") is not None:
                                        final_res = payload["result"]
                            if final_res is not None:
                                st.session_state.report_result = final_res
                                st.session_state.report_markers = final_res.markers
                            flush_langfuse()
                            status.update(label="Analysis complete", state="complete")
                        except ValueError as exc:
                            status.update(label="Invalid PDF", state="error")
                            st.error(str(exc))

        if st.session_state.report_markers:
            st.dataframe(marker_rows_for_table(st.session_state.report_markers), use_container_width=True)
        if st.session_state.report_result is not None:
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


if __name__ == "__main__":
    main()
