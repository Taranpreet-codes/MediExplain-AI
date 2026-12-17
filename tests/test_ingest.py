"""Tests for Phase 1 data integrity, sample PDFs, and Chroma ingestion."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pdfplumber
import pytest

from src.rag.ingest import (
    PrefixedEmbeddings,
    ingest,
    load_and_chunk_reference_files,
    parse_front_matter,
)

REF_DIR = Path("data/reference")
SOURCES_PATH = Path("data/sources.json")
RANGES_PATH = Path("data/reference_ranges.json")
MANIFEST_PATH = Path("data/samples/manifest.json")
SAMPLES_DIR = Path("data/samples")


def test_reference_pages_front_matter_and_no_ency() -> None:
    md_files = sorted(REF_DIR.glob("*.md"))
    assert len(md_files) >= 10
    required_keys = {"doc_id", "title", "url", "panel", "analyte", "retrieved_on", "license"}
    for path in md_files:
        text = path.read_text(encoding="utf-8")
        assert "/ency/" not in text, f"Forbidden /ency/ found in {path}"
        assert "Source: MedlinePlus, National Library of Medicine." in text
        meta, body = parse_front_matter(text)
        assert required_keys.issubset(meta.keys()), f"Missing front matter in {path}"
        assert meta["url"].startswith("https://medlineplus.gov/")
        assert len(body) > 200


def test_sources_json_covers_and_matches_reference_files() -> None:
    sources = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    doc_ids = {entry["doc_id"] for entry in sources}
    md_ids = {p.stem for p in REF_DIR.glob("*.md")}
    assert doc_ids == md_ids
    for entry in sources:
        assert "/ency/" not in entry["url"]
        assert entry["url"].startswith("https://medlineplus.gov/")
        assert isinstance(entry["covers"], list) and len(entry["covers"]) >= 1


def test_reference_ranges_numbers_match_excerpts_and_saved_pages() -> None:
    ranges = json.loads(RANGES_PATH.read_text(encoding="utf-8"))
    sources = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    url_to_doc = {s["url"]: (REF_DIR / f"{s['doc_id']}.md").read_text(encoding="utf-8") for s in sources}

    assert len(ranges) == 13
    for entry in ranges:
        url = entry["source_url"]
        assert url in url_to_doc
        excerpt = entry["source_excerpt"]
        assert excerpt in url_to_doc[url], f"Excerpt not found in {url}: {excerpt}"
        numbers = re.findall(r"\d+", entry["rule"])
        assert numbers, f"No numbers in rule: {entry['rule']}"
        for num in numbers:
            assert num in excerpt, f"Number {num} missing from excerpt {excerpt}"


def test_prefixed_embeddings_adds_search_document_prefix() -> None:
    mock_base = MagicMock()
    mock_base.embed_documents.return_value = [[0.1, 0.2]]
    mock_base.embed_query.return_value = [0.3, 0.4]

    wrapper = PrefixedEmbeddings(mock_base)
    wrapper.embed_documents(["Hemoglobin test text"])
    wrapper.embed_query("What is hemoglobin?")

    sent_docs = mock_base.embed_documents.call_args[0][0]
    sent_query = mock_base.embed_query.call_args[0][0]
    assert all(doc.startswith("search_document: ") for doc in sent_docs)
    assert sent_query.startswith("search_query: ")


def test_chunks_have_metadata_and_no_ency() -> None:
    chunks = load_and_chunk_reference_files(REF_DIR)
    assert len(chunks) > 30
    required_meta = {
        "doc_id",
        "chunk_id",
        "title",
        "url",
        "source",
        "panel",
        "analyte",
        "section",
        "retrieved_on",
        "license",
    }
    for chunk in chunks:
        assert required_meta.issubset(chunk.metadata.keys())
        assert "/ency/" not in chunk.page_content
        assert "/ency/" not in chunk.metadata["url"]
        assert chunk.page_content.startswith(chunk.metadata["title"])


def test_ingest_idempotent_with_mock_embeddings(tmp_path: Path) -> None:
    mock_base = MagicMock()
    mock_base.embed_documents.side_effect = lambda texts: [[0.01] * 8 for _ in texts]
    mock_base.embed_query.return_value = [0.01] * 8

    chroma_dir = tmp_path / "chroma"
    first = ingest(ref_dir=REF_DIR, chroma_dir=chroma_dir, rebuild=True, embeddings=mock_base)
    second = ingest(ref_dir=REF_DIR, chroma_dir=chroma_dir, rebuild=False, embeddings=mock_base)

    assert first["new_chunks"] == first["total_chunks"]
    assert first["new_chunks"] > 0
    assert second["new_chunks"] == 0
    assert second["total_stored"] == first["total_stored"]


def test_sample_pdfs_match_manifest_and_tc09_page2_blank() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert len(manifest) == 12

    for item in manifest:
        pdf_path = SAMPLES_DIR / item["file"]
        assert pdf_path.exists(), f"Missing sample PDF: {pdf_path}"
        with pdfplumber.open(pdf_path) as pdf:
            full_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
            assert "SYNTHETIC SAMPLE" in full_text
            for row in item["rows"]:
                assert row["name"] in full_text
                if row["value_text"]:
                    assert row["value_text"] in full_text
                if row["unit"]:
                    assert row["unit"] in full_text
                if row["printed_range"]:
                    assert row["printed_range"] in full_text
            if item["file"] == "tc09_unreadable.pdf":
                assert len(pdf.pages) == 2
                assert (pdf.pages[1].extract_text() or "").strip() == ""


@pytest.mark.ollama
def test_live_ingest_and_embedding_dim() -> None:
    from src.config import get_embeddings

    embedder = PrefixedEmbeddings(get_embeddings())
    vec = embedder.embed_query("What does a hemoglobin test measure?")
    assert len(vec) == 768
