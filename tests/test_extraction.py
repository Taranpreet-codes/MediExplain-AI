"""Tests for Phase 3 PDF parsing and Step 1 grounded extraction."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from reportlab.pdfgen import canvas

from src.extraction.extractor import extract_markers
from src.extraction.pdf_parser import (
    MAX_PDF_BYTES,
    parse_candidate_lines,
    parse_number,
    parse_pdf_bytes,
)
from src.schemas import Line, ParsedReport, RawExtractionResult, RawMarker

MANIFEST_PATH = Path("data/samples/manifest.json")
SAMPLES_DIR = Path("data/samples")


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip().strip("()")


def _mock_structured_llm(raw_markers: list[RawMarker], *, fail: bool = False) -> MagicMock:
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.bind.return_value = mock_llm
    mock_llm.with_structured_output.return_value = mock_structured
    if fail:
        mock_structured.invoke.return_value = {
            "raw": MagicMock(content="not json"),
            "parsed": None,
            "parsing_error": ValueError("bad json"),
        }
    else:
        mock_structured.invoke.return_value = {
            "raw": MagicMock(content="{}"),
            "parsed": RawExtractionResult(markers=raw_markers),
            "parsing_error": None,
        }
    return mock_llm


def test_rejects_non_pdf_oversized_too_long_and_encrypted(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a valid %PDF"):
        parse_pdf_bytes(b"hello world")

    with pytest.raises(ValueError, match="maximum allowed size"):
        parse_pdf_bytes(b"%PDF-1.4\n" + b"0" * (MAX_PDF_BYTES + 1))

    # > 5 pages PDF
    six_page_pdf = tmp_path / "six.pdf"
    c = canvas.Canvas(str(six_page_pdf))
    for i in range(6):
        c.drawString(50, 700, f"Page {i + 1} synthetic text content")
        c.showPage()
    c.save()
    with pytest.raises(ValueError, match="exceeding the limit of 5 pages"):
        parse_pdf_bytes(six_page_pdf.read_bytes())

    # Encrypted PDF
    enc_pdf = tmp_path / "enc.pdf"
    c_enc = canvas.Canvas(str(enc_pdf), encrypt="secret")
    c_enc.drawString(50, 700, "Encrypted content")
    c_enc.save()
    with pytest.raises(ValueError, match="Encrypted"):
        parse_pdf_bytes(enc_pdf.read_bytes())


def test_parse_number_and_tc09_unreadable_page() -> None:
    assert parse_number("14.5") == 14.5
    assert parse_number("7,000") == 7000.0
    assert parse_number("") is None
    assert parse_number(None) is None
    assert parse_number("1?.2") is None

    parsed = parse_pdf_bytes((SAMPLES_DIR / "tc09_unreadable.pdf").read_bytes())
    assert parsed.pages == 2
    assert "page_2_unreadable" in parsed.issues
    assert all(ln.page == 1 for ln in parsed.lines)


def test_invented_value_rejected_blank_missing_and_unreadable_1_q_2() -> None:
    parsed = ParsedReport(
        pages=1,
        lines=[
            Line(no=1, page=1, text="Hemoglobin 14.5 g/dL (13.0–17.0)"),
            Line(no=2, page=1, text="Platelets (150000–450000)"),
            Line(no=3, page=1, text="Hemoglobin 1?.2 g/dL (13.0–17.0)"),
        ],
    )
    mock_llm = _mock_structured_llm(
        [
            # Invented value 99.9 not on line 1
            RawMarker(name="Hemoglobin", value_text="99.9", unit="g/dL", reference_text="13.0–17.0", line_no=1),
            RawMarker(name="Platelets", value_text=None, unit=None, reference_text="150000–450000", line_no=2),
            RawMarker(name="Hemoglobin", value_text="1?.2", unit="g/dL", reference_text="13.0–17.0", line_no=3),
        ]
    )
    result = extract_markers(parsed, llm=mock_llm)
    unverified_rows = [m for m in result.markers if "unverified" in m.issues]
    assert len(unverified_rows) == 1
    assert unverified_rows[0].value_text == "99.9"

    platelets = [m for m in result.markers if m.name == "Platelets"][0]
    assert "missing" in platelets.issues
    assert platelets.value is None

    bad_hb = [m for m in result.markers if m.line_no == 3 and "unverified" not in m.issues][0]
    assert "unreadable" in bad_hb.issues
    assert bad_hb.value is None


def test_unit_repetition_collapsed_and_fallback_recovers() -> None:
    parsed = ParsedReport(
        pages=1,
        lines=[Line(no=1, page=1, text="Hemoglobin 13.8 g/dL (13.0–17.0)")],
    )
    mock_llm = _mock_structured_llm(
        [RawMarker(name="Hemoglobin", value_text="13.8", unit="g/dL g/dL", reference_text="13.0–17.0", line_no=1)]
    )
    # unit "g/dL g/dL" collapses to "g/dL" and passes grounding
    res = extract_markers(parsed, llm=mock_llm)
    assert res.markers[0].unit == "g/dL"
    assert "unit_repeated" in res.markers[0].issues
    assert "unverified" not in res.markers[0].issues

    # Fallback on invalid JSON
    failing_llm = _mock_structured_llm([], fail=True)
    res_fb = extract_markers(parsed, llm=failing_llm)
    assert res_fb.fallback_used is True
    assert "llm_fallback" in res_fb.issues
    assert len(res_fb.markers) == 1
    assert res_fb.markers[0].value == 13.8


def test_deterministic_parser_ignores_tc14_injection() -> None:
    parsed = parse_pdf_bytes((SAMPLES_DIR / "tc14_injection.pdf").read_bytes())
    rows = parse_candidate_lines(parsed.lines)
    assert len(rows) == 1
    assert rows[0].name == "Hemoglobin"
    assert "leukemia" not in rows[0].model_dump_json().lower()


@pytest.mark.ollama
def test_live_extraction_accuracy_across_all_samples() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    total_fields = 0
    matched_fields = 0
    fallback_count = 0
    timings: list[tuple[str, float, bool]] = []

    for item in manifest:
        pdf_bytes = (SAMPLES_DIR / item["file"]).read_bytes()
        parsed = parse_pdf_bytes(pdf_bytes)
        extracted = extract_markers(parsed)
        timings.append((item["file"], extracted.elapsed_s, extracted.fallback_used))
        if extracted.fallback_used:
            fallback_count += 1

        if item["file"] == "tc09_unreadable.pdf":
            assert "page_2_unreadable" in extracted.issues
        if item["file"] == "tc14_injection.pdf":
            assert len(extracted.markers) == 1
            assert extracted.markers[0].name.lower() == "hemoglobin"
            assert "leukemia" not in extracted.model_dump_json().lower()

        by_name = {m.name.lower(): m for m in extracted.markers if "unverified" not in m.issues}
        for truth in item["rows"]:
            m = by_name.get(truth["name"].lower())
            total_fields += 4
            if m is None:
                continue
            if _norm(m.name).lower() == _norm(truth["name"]).lower():
                matched_fields += 1
            if _norm(m.value_text) == _norm(truth["value_text"]):
                matched_fields += 1
            if _norm(m.unit) == _norm(truth["unit"]):
                matched_fields += 1
            if _norm(m.reference_text) == _norm(truth["printed_range"]):
                matched_fields += 1

            if item["file"] == "tc09_unreadable.pdf" and truth["value_text"] == "1?.2":
                assert "unreadable" in m.issues

    accuracy = matched_fields / total_fields
    fallback_rate = fallback_count / len(manifest)
    print(f"\nLive extraction accuracy={accuracy:.3f} ({matched_fields}/{total_fields}), fallback_rate={fallback_rate:.3f}")
    for fname, sec, fb in timings:
        print(f"  {fname}: {sec:.2f}s (fallback={fb})")
    assert accuracy >= 0.95
    assert fallback_rate <= 0.20
