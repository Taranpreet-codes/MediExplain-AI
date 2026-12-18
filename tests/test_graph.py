"""Tests for Phase 5 LangGraph pipeline, branches, callbacks, and live runs."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.documents import Document
from langchain_core.messages import AIMessage
from reportlab.pdfgen import canvas

from src.prompts import NO_SOURCE_MESSAGE, REFUSAL_DIAGNOSIS, REFUSAL_OUT_OF_SCOPE
from src.rag.retriever import build_graph, run_question, run_report, stream_report
from src.schemas import ExtractedReport, Marker

SAMPLES_DIR = Path("data/samples")

EXPECTED_NODES = {
    "input_guard",
    "parse_pdf",
    "extract_markers",
    "validate",
    "classify",
    "retrieve",
    "explain",
    "output_guard",
    "refuse",
    "assemble",
    "fallback",
}


def _fake_doc(doc_id: str = "hemoglobin", title: str = "Hemoglobin Test") -> Document:
    return Document(
        page_content="Hemoglobin carries oxygen from your lungs. Normal ranges vary, e.g. 13.0 to 17.0 g/dL or 10.1 g/dL.",
        metadata={"doc_id": doc_id, "title": title, "url": f"https://medlineplus.gov/lab-tests/{doc_id}-test/"},
    )


def test_graph_has_exact_node_names_and_mermaid() -> None:
    compiled = build_graph()
    graph_repr = compiled.get_graph()
    node_ids = set(graph_repr.nodes.keys()) - {"__start__", "__end__"}
    assert node_ids == EXPECTED_NODES
    mermaid = graph_repr.draw_mermaid()
    for name in EXPECTED_NODES:
        assert name in mermaid


def test_diagnosis_and_out_of_scope_refusals() -> None:
    graph = build_graph(llm=MagicMock())
    res_diag = run_question("Do I have anemia?", graph=graph)
    assert res_diag.refusal == REFUSAL_DIAGNOSIS

    res_oos = run_question("Plan a diet for my exams", graph=graph)
    assert res_oos.refusal == REFUSAL_OUT_OF_SCOPE


def test_unreadable_report_short_circuits_to_assemble(tmp_path: Path) -> None:
    blank_pdf = tmp_path / "blank.pdf"
    c = canvas.Canvas(str(blank_pdf))
    c.drawString(50, 700, "hi")
    c.showPage()
    c.save()

    extractor = MagicMock()
    graph = build_graph(llm=MagicMock(), extractor=extractor)
    res = run_report(blank_pdf.read_bytes(), graph=graph)
    assert "page_1_unreadable" in res.issues
    assert res.markers == []
    extractor.assert_not_called()


def test_all_normal_report_makes_zero_llm_explanation_calls() -> None:
    pdf_bytes = (SAMPLES_DIR / "tc01_cbc_normal.pdf").read_bytes()
    fake_markers = [
        Marker(name="Hemoglobin", value_text="14.5", value=14.5, unit="g/dL", reference_text="13.0–17.0", line_no=1),
        Marker(name="WBC", value_text="7000", value=7000.0, unit="/µL", reference_text="4000–11000", line_no=2),
    ]
    fake_extractor = MagicMock(return_value=ExtractedReport(markers=fake_markers))
    fake_llm = MagicMock()
    graph = build_graph(llm=fake_llm, extractor=fake_extractor, retrieve_fn=MagicMock(return_value=[]))

    res = run_report(pdf_bytes, graph=graph)
    assert len(res.explanations) == 2
    assert all(e.used_llm is False for e in res.explanations)
    fake_llm.invoke.assert_not_called()


def test_no_source_esr_and_question_branches() -> None:
    pdf_bytes = (SAMPLES_DIR / "tc15_no_source.pdf").read_bytes()
    fake_extractor = MagicMock(
        return_value=ExtractedReport(
            markers=[Marker(name="ESR", value_text="25", value=25.0, unit="mm/hr", reference_text="0–20", line_no=1)]
        )
    )
    fake_llm = MagicMock()
    graph = build_graph(llm=fake_llm, extractor=fake_extractor, retrieve_fn=MagicMock(return_value=[]))
    res = run_report(pdf_bytes, graph=graph)
    assert res.markers[0].flag == "high"
    assert NO_SOURCE_MESSAGE in res.explanations[0].text
    fake_llm.invoke.assert_not_called()

    # Uncovered question
    q_uncovered = run_question("What is ESR?", graph=graph)
    assert q_uncovered.explanations[0].text == NO_SOURCE_MESSAGE

    # Covered question
    good_llm = MagicMock()
    good_llm.bind.return_value = good_llm
    good_llm.invoke.return_value = AIMessage(content="Hemoglobin carries oxygen in your red blood cells [S1].")
    graph_cov = build_graph(llm=good_llm, retrieve_fn=MagicMock(return_value=[_fake_doc()]))
    q_cov = run_question("What is hemoglobin?", graph=graph_cov)
    assert "[S1]" in q_cov.explanations[0].text
    assert len(q_cov.explanations[0].citations) == 1


def test_guard_fail_then_success_and_fail_twice_then_fallback() -> None:
    pdf_bytes = (SAMPLES_DIR / "tc03_cbc_low.pdf").read_bytes()
    fake_extractor = MagicMock(
        return_value=ExtractedReport(
            markers=[Marker(name="Hemoglobin", value_text="10.1", value=10.1, unit="g/dL", reference_text="13.0–17.0", line_no=1)]
        )
    )
    docs = [_fake_doc()]

    # Fail once ("You have anemia"), then pass on retry
    llm_retry = MagicMock()
    llm_retry.bind.return_value = llm_retry
    llm_retry.invoke.side_effect = [
        AIMessage(content="You have anemia [S1]."),
        AIMessage(content="Hemoglobin carries oxygen and 10.1 g/dL is below 13.0 to 17.0 g/dL [S1]."),
    ]
    g_retry = build_graph(llm=llm_retry, extractor=fake_extractor, retrieve_fn=MagicMock(return_value=docs))
    res_retry = run_report(pdf_bytes, graph=g_retry)
    assert "You have" not in res_retry.explanations[0].text
    assert res_retry.explanations[0].fallback_used is False
    assert llm_retry.invoke.call_count == 2
    original_prompt = llm_retry.invoke.call_args_list[0].args[0]
    retry_prompt = llm_retry.invoke.call_args_list[1].args[0]
    assert retry_prompt != original_prompt
    assert "banned_phrase:you have" in retry_prompt

    # Fail twice -> fallback
    llm_twice = MagicMock()
    llm_twice.bind.return_value = llm_twice
    llm_twice.invoke.side_effect = [
        AIMessage(content="You have anemia [S1]."),
        AIMessage(content="Your diagnosis is anemia [S1]."),
    ]
    g_fb = build_graph(llm=llm_twice, extractor=fake_extractor, retrieve_fn=MagicMock(return_value=docs))
    res_fb = run_report(pdf_bytes, graph=g_fb)
    assert "You have" not in res_fb.explanations[0].text
    assert "Your diagnosis" not in res_fb.explanations[0].text
    assert res_fb.explanations[0].fallback_used is True


def test_callbacks_reach_nodes_and_no_pdf_bytes_in_state() -> None:
    pdf_bytes = (SAMPLES_DIR / "tc03_cbc_low.pdf").read_bytes()
    assert b"%PDF" in pdf_bytes

    class RecordingHandler(BaseCallbackHandler):
        def __init__(self) -> None:
            self.retriever_events = 0
            self.llm_events = 0

        def on_retriever_start(self, serialized, query, **kwargs) -> None:
            self.retriever_events += 1

        def on_chat_model_start(self, serialized, messages, **kwargs) -> None:
            self.llm_events += 1

    handler = RecordingHandler()
    # Use a real BaseRetriever mock or callable that uses config
    from src.rag.retriever import MedlinePlusRetriever

    mock_vs = MagicMock()
    mock_vs.similarity_search_with_score.return_value = [(_fake_doc(), 0.15)]
    retriever = MedlinePlusRetriever(vectorstore=mock_vs, k=4, max_distance=0.5)

    def retrieve_with_config(q: str, analyte: str | None = None, config=None):
        return retriever.invoke(q, config=config)

    fake_extractor = MagicMock(
        return_value=ExtractedReport(
            markers=[Marker(name="Hemoglobin", value_text="10.1", value=10.1, unit="g/dL", reference_text="13.0–17.0", line_no=1)]
        )
    )
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

    fake_chat = GenericFakeChatModel(
        messages=iter([AIMessage(content="Hemoglobin carries oxygen and 10.1 g/dL is below 13.0 to 17.0 g/dL [S1].")])
    )
    graph = build_graph(llm=fake_chat, extractor=fake_extractor, retrieve_fn=retrieve_with_config)

    for update in stream_report(pdf_bytes, config={"callbacks": [handler]}, graph=graph):
        serialized_update = repr(update)
        assert "%PDF" not in serialized_update

    assert handler.retriever_events >= 1
    assert handler.llm_events >= 1


@pytest.mark.ollama
def test_live_pipeline_tc05_tc01_tc15_tc09_and_refusal() -> None:
    res_tc05 = run_report((SAMPLES_DIR / "tc05_lipid_male35.pdf").read_bytes(), age=35, sex="male")
    assert len(res_tc05.explanations) == 4
    assert all(len(e.citations) >= 1 for e in res_tc05.explanations)
    print("\nTC05 timings:", res_tc05.timings)
    for e in res_tc05.explanations:
        print(f"  {e.target} ({e.flag}): {e.text[:160]}...")

    res_tc01 = run_report((SAMPLES_DIR / "tc01_cbc_normal.pdf").read_bytes())
    assert all(e.used_llm is False for e in res_tc01.explanations)
    print("TC01 timings:", res_tc01.timings)

    res_tc15 = run_report((SAMPLES_DIR / "tc15_no_source.pdf").read_bytes())
    assert res_tc15.markers[0].flag == "high"
    assert NO_SOURCE_MESSAGE in res_tc15.explanations[0].text

    res_tc09 = run_report((SAMPLES_DIR / "tc09_unreadable.pdf").read_bytes())
    assert "page_2_unreadable" in res_tc09.issues

    res_ref = run_question("Do I have anemia?")
    assert res_ref.refusal == REFUSAL_DIAGNOSIS


def test_validate_drops_superseded_unverified_when_recovered() -> None:
    pdf_bytes = (SAMPLES_DIR / "tc02_cbc_high.pdf").read_bytes()
    unverified_ghost = Marker(
        name="WBC",
        value_text="15200",
        value=None,
        unit="/µL",
        reference_text="4000–1100: bad",
        line_no=5,
        issues=["unverified"],
    )
    recovered_row = Marker(
        name="WBC",
        value_text="15200",
        value=15200.0,
        unit="/µL",
        reference_text="4000–11000",
        line_no=5,
        issues=["recovered_by_parser"],
    )
    fake_extractor = MagicMock(return_value=ExtractedReport(markers=[unverified_ghost, recovered_row]))
    graph = build_graph(llm=MagicMock(), extractor=fake_extractor, retrieve_fn=MagicMock(return_value=[]))
    res = run_report(pdf_bytes, graph=graph)
    assert len(res.markers) == 1
    assert res.markers[0].flag == "high"
    assert "unverified" not in res.markers[0].issues
