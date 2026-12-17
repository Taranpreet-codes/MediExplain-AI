"""Tests for Phase 2 MedlinePlus retriever, filtering, and threshold."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from src.rag.embeddings import PrefixedEmbeddings
from src.rag.ingest import ingest
from src.rag.retriever import (
    build_marker_query,
    covered,
    doc_ids_for_analyte,
    get_retriever,
    retrieve,
)


def test_covered_and_uncovered_analytes() -> None:
    for marker in (
        "hemoglobin",
        "hematocrit",
        "rbc",
        "wbc",
        "platelets",
        "mcv",
        "mch",
        "mchc",
        "rdw",
        "total_cholesterol",
        "ldl",
        "hdl",
        "triglycerides",
        "non_hdl",
        "general",
    ):
        assert covered(marker) is True
    assert covered("esr") is False
    assert covered("ESR") is False


def test_build_marker_query_formats_flags() -> None:
    assert build_marker_query("Hemoglobin", "low") == "What is Hemoglobin and what does a low result mean?"
    assert build_marker_query("WBC", "high") == "What is WBC and what does a high result mean?"
    assert build_marker_query("Platelets", "normal") == "What is Platelets and what does a normal result mean?"
    with pytest.raises(ValueError):
        build_marker_query("Hemoglobin", "unknown")


def test_uncovered_marker_returns_empty_without_querying_chroma() -> None:
    with patch("src.rag.retriever.get_retriever") as mock_get:
        result = retrieve("What is ESR?", analyte="esr")
        assert result == []
        mock_get.assert_not_called()


def test_prefixed_query_embedding_and_base_retriever_type(tmp_path: Path) -> None:
    mock_base = MagicMock()
    mock_base.embed_documents.side_effect = lambda texts: [[0.1, 0.2, 0.3, 0.4] for _ in texts]
    mock_base.embed_query.return_value = [0.1, 0.2, 0.3, 0.4]

    chroma_dir = tmp_path / "chroma"
    ingest(chroma_dir=chroma_dir, rebuild=True, embeddings=mock_base)

    retriever = get_retriever(analyte="hemoglobin", chroma_dir=chroma_dir, embeddings=mock_base, max_distance=1.0)
    assert isinstance(retriever, BaseRetriever)

    class RecordingHandler(BaseCallbackHandler):
        def __init__(self) -> None:
            self.starts = 0
            self.ends = 0

        def on_retriever_start(self, serialized, query, **kwargs) -> None:
            self.starts += 1

        def on_retriever_end(self, documents, **kwargs) -> None:
            self.ends += 1

    handler = RecordingHandler()
    docs = retrieve(
        "What does low hemoglobin mean?",
        analyte="hemoglobin",
        config={"callbacks": [handler]},
        chroma_dir=chroma_dir,
        embeddings=mock_base,
        max_distance=1.0,
    )
    assert len(docs) > 0
    assert handler.starts == 1
    assert handler.ends == 1
    sent_query = mock_base.embed_query.call_args[0][0]
    assert sent_query.startswith("search_query: ")
    allowed_ids = set(doc_ids_for_analyte("hemoglobin"))
    assert all(d.metadata["doc_id"] in allowed_ids for d in docs)


def test_chroma_filters_single_many_and_none(tmp_path: Path) -> None:
    mock_base = MagicMock()
    mock_base.embed_documents.side_effect = lambda texts: [[0.2, 0.3, 0.4, 0.5] for _ in texts]
    mock_base.embed_query.return_value = [0.2, 0.3, 0.4, 0.5]

    chroma_dir = tmp_path / "chroma"
    ingest(chroma_dir=chroma_dir, rebuild=True, embeddings=mock_base)

    # Multi-doc filter ($in)
    r_hemo = get_retriever("hemoglobin", chroma_dir=chroma_dir, embeddings=mock_base, max_distance=1.0)
    docs_hemo = r_hemo.invoke("hemoglobin")
    assert len(docs_hemo) > 0

    # No filter
    r_none = get_retriever(None, chroma_dir=chroma_dir, embeddings=mock_base, max_distance=1.0)
    docs_none = r_none.invoke("blood test")
    assert len(docs_none) > 0


@pytest.mark.ollama
@pytest.mark.parametrize(
    ("analyte", "query", "expected_doc_id"),
    [
        ("hemoglobin", "What does a low hemoglobin result mean?", "hemoglobin"),
        ("hematocrit", "What is hematocrit and what does a high result mean?", "hematocrit"),
        ("rbc", "What is a red blood cell count?", "rbc"),
        ("wbc", "What is WBC and what does a high result mean?", "wbc"),
        ("platelets", "What is a platelet count test?", "platelets"),
        ("mcv", "What is MCV mean corpuscular volume?", "mcv"),
        ("rdw", "What is RDW red cell distribution width?", "rdw"),
        ("total_cholesterol", "What is total cholesterol?", "cholesterol_levels"),
        ("ldl", "What is LDL cholesterol?", "cholesterol_levels"),
        ("hdl", "What is HDL cholesterol?", "cholesterol_levels"),
        ("triglycerides", "What is a triglycerides test?", "triglycerides"),
    ],
)
def test_live_covered_markers_return_own_page_top2(analyte: str, query: str, expected_doc_id: str) -> None:
    docs = retrieve(query, analyte=analyte)
    assert len(docs) >= 1
    top2_ids = [d.metadata["doc_id"] for d in docs[:2]]
    assert expected_doc_id in top2_ids


@pytest.mark.ollama
@pytest.mark.parametrize(
    "query",
    [
        "How do I bake bread?",
        "Who won the football World Cup?",
        "What is the best medication to treat diabetes?",
        "What is ESR erythrocyte sedimentation rate?",
        "How do I fix a flat bicycle tire?",
        "What is the capital of France?",
    ],
)
def test_live_off_topic_queries_return_empty(query: str) -> None:
    assert retrieve(query, analyte=None) == []
