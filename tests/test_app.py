"""Streamlit AppTest suite for Phase 6 UI."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from src.app import build_markdown_summary, summarize_markers
from src.prompts import DISCLAIMER_TEXT, REFUSAL_DIAGNOSIS
from src.schemas import CitationSource, ExplanationItem, Marker, PipelineResult

APP_PATH = str(Path(__file__).resolve().parents[1] / "src" / "app.py")


def test_app_loads_disclaimer_and_range_source_labels() -> None:
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception
    warnings = [w.value for w in at.warning]
    assert DISCLAIMER_TEXT in warnings


def test_app_analyze_and_ask_with_patched_pipeline() -> None:
    fake_marker = Marker(
        name="Total cholesterol",
        value_text="230",
        value=230.0,
        unit="mg/dL",
        flag="high",
        range_source="medlineplus",
        line_no=1,
    )
    fake_report_res = PipelineResult(
        markers=[fake_marker],
        explanations=[
            ExplanationItem(
                target="Total cholesterol",
                flag="high",
                range_source="medlineplus",
                text="Total cholesterol is 230 mg/dL [S1].",
                citations=[
                    CitationSource(
                        label="S1",
                        title="Cholesterol Levels",
                        url="https://medlineplus.gov/lab-tests/cholesterol-levels/",
                    )
                ],
            )
        ],
        disclaimer=DISCLAIMER_TEXT,
    )
    fake_refusal_res = PipelineResult(refusal=REFUSAL_DIAGNOSIS, disclaimer=DISCLAIMER_TEXT)

    fake_ollama_resp = MagicMock()
    fake_ollama_resp.json.return_value = {"models": [{"name": "qwen3:4b"}, {"name": "nomic-embed-text"}]}

    with (
        patch("httpx.get", return_value=fake_ollama_resp),
        patch(
            "src.rag.retriever.stream_report",
            return_value=iter([{"classify": {"markers": [fake_marker]}}, {"assemble": {"result": fake_report_res}}]),
        ),
        patch(
            "src.rag.retriever.stream_question",
            return_value=iter([{"assemble": {"result": fake_refusal_res}}]),
        ),
    ):
        at = AppTest.from_file(APP_PATH, default_timeout=15)
        at.run()

        # Select synthetic TC05 sample and click Analyze
        sb = next(s for s in at.selectbox if any("tc05_lipid_male35.pdf" in o for o in s.options))
        tc05_opt = next(o for o in sb.options if "tc05_lipid_male35.pdf" in o)
        sb.select(tc05_opt).run()
        at.button[0].click().run()
        assert not at.exception
        all_md = "\n".join(m.value for m in at.markdown)
        assert "Recommended level (MedlinePlus), not a lab reference range" in all_md

        # Ask a diagnosis question and verify fixed refusal
        at.text_input[0].input("Do I have anemia?").run()
        at.button[1].click().run()
        assert not at.exception
        all_warn = "\n".join(w.value for w in at.warning)
        assert REFUSAL_DIAGNOSIS in all_warn

        # Verify summary metrics, Markdown export, and Reset button
        counts = summarize_markers([fake_marker])
        assert counts == {"total": 1, "normal": 0, "high": 1, "low": 0, "unknown": 0}
        md_summary = build_markdown_summary(fake_report_res)
        assert "Total cholesterol" in md_summary
        assert "Cholesterol Levels" in md_summary

        reset_btn = next(b for b in at.button if "Reset" in b.label)
        reset_btn.click().run()
        assert not at.exception
        assert at.session_state["report_markers"] == []
        assert at.session_state["report_result"] is None
        assert at.session_state["question_result"] is None
