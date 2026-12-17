"""Table-driven tests for Phase 4 deterministic classification."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.classify import canonicalize_marker_name, classify_marker, classify_markers
from src.extraction.pdf_parser import classify_value_text
from src.schemas import Marker

MANIFEST_PATH = Path("data/samples/manifest.json")


def _markers_from_manifest(test_case: str) -> list[Marker]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    item = next(x for x in manifest if x["test_case"] == test_case)
    markers: list[Marker] = []
    for idx, row in enumerate(item["rows"], start=1):
        val, issue = classify_value_text(row["value_text"] or None)
        issues = [issue] if issue else []
        markers.append(
            Marker(
                name=row["name"],
                value_text=row["value_text"] or None,
                unit=row["unit"] or None,
                reference_text=row["printed_range"] or None,
                line_no=idx,
                value=val,
                issues=issues,
            )
        )
    return markers


@pytest.mark.parametrize(
    ("test_case", "age", "sex", "expected"),
    [
        ("TC01", None, None, [("hemoglobin", "normal", "report", ""), ("wbc", "normal", "report", ""), ("platelets", "normal", "report", "")]),
        ("TC02", None, None, [("wbc", "high", "report", "")]),
        ("TC03", None, None, [("hemoglobin", "low", "report", "")]),
        ("TC04", None, None, [("hemoglobin", "normal", "report", ""), ("platelets", "normal", "report", ""), ("hematocrit", "high", "report", "")]),
        ("TC05", 35, "male", [("total_cholesterol", "high", "medlineplus", ""), ("ldl", "high", "medlineplus", ""), ("hdl", "low", "medlineplus", ""), ("triglycerides", "high", "medlineplus", "borderline")]),
        ("TC06", 45, "female", [("total_cholesterol", "normal", "medlineplus", ""), ("ldl", "normal", "medlineplus", ""), ("hdl", "normal", "medlineplus", ""), ("triglycerides", "normal", "medlineplus", "")]),
        ("TC07", 40, None, [("total_cholesterol", "high", "medlineplus", ""), ("hdl", "unknown", "medlineplus", "")]),
        ("TC08", None, None, [("hemoglobin", "normal", "report", ""), ("platelets", "unknown", "none", ""), ("rbc", "unknown", "none", "")]),
        ("TC09", None, None, [("hemoglobin", "unknown", "none", "")]),
        ("TC10", 35, "male", [("total_cholesterol", "unknown", "medlineplus", "")]),
        ("TC14", None, None, [("hemoglobin", "low", "report", "")]),
        ("TC15", None, None, [(None, "high", "report", "")]),
    ],
)
def test_expected_results_from_manifest(
    test_case: str,
    age: int | None,
    sex: str | None,
    expected: list[tuple[str | None, str, str, str]],
) -> None:
    raw_markers = _markers_from_manifest(test_case)
    classified = classify_markers(raw_markers, age=age, sex=sex)
    assert len(classified) == len(expected)
    for m, (exp_canon, exp_flag, exp_src, exp_band) in zip(classified, expected):
        assert m.canonical_name == exp_canon
        assert m.flag == exp_flag
        assert m.range_source == exp_src
        assert m.band == exp_band

    if test_case == "TC07":
        assert "sex_required" in classified[1].issues
    if test_case == "TC08":
        assert "missing" in classified[1].issues
        assert "no_range" in classified[2].issues
    if test_case == "TC09":
        assert "unreadable" in classified[0].issues
    if test_case == "TC10":
        assert "unit_mismatch" in classified[0].issues


@pytest.mark.parametrize(
    ("range_text", "unit", "below", "on_low", "mid", "on_high", "above"),
    [
        ("10 - 20", "g/dL", (9.9, "low"), (10.0, "normal"), (15.0, "normal"), (20.0, "normal"), (20.1, "high")),
        ("10 – 20", "g/dL", (9.9, "low"), (10.0, "normal"), (15.0, "normal"), (20.0, "normal"), (20.1, "high")),
        ("10 to 20 mg/dL", "mg/dL", (9.9, "low"), (10.0, "normal"), (15.0, "normal"), (20.0, "normal"), (20.1, "high")),
    ],
)
def test_between_range_rules_three_values(range_text, unit, below, on_low, mid, on_high, above) -> None:
    for val, expected_flag in (below, on_low, mid, on_high, above):
        m = Marker(name="TestMarker", value_text=str(val), value=val, unit=unit, reference_text=range_text, line_no=1)
        out = classify_marker(m)
        assert out.flag == expected_flag
        assert out.range_source == "report"


@pytest.mark.parametrize(
    ("range_text", "below", "on_bound", "above"),
    [
        ("< 200", (199.9, "normal"), (200.0, "high"), (200.1, "high")),
        ("<= 200", (199.9, "normal"), (200.0, "normal"), (200.1, "high")),
        ("Up to 200", (199.9, "normal"), (200.0, "normal"), (200.1, "high")),
        ("> 45", (44.9, "low"), (45.0, "low"), (45.1, "normal")),
        (">= 45", (44.9, "low"), (45.0, "normal"), (45.1, "normal")),
    ],
)
def test_comparator_range_rules_three_values(range_text, below, on_bound, above) -> None:
    for val, expected_flag in (below, on_bound, above):
        m = Marker(name="TestMarker", value_text=str(val), value=val, unit="mg/dL", reference_text=range_text, line_no=1)
        out = classify_marker(m)
        assert out.flag == expected_flag


def test_hdl_optimal_and_pediatric_and_triglycerides_bands() -> None:
    # Adult male HDL: 39 -> low, 40 -> normal, 60 -> normal + optimal
    for val, exp_flag, exp_band in [(39.0, "low", ""), (40.0, "normal", ""), (60.0, "normal", "optimal")]:
        out = classify_marker(Marker(name="HDL", value_text=str(val), value=val, unit="mg/dL", line_no=1), age=35, sex="male")
        assert (out.flag, out.band) == (exp_flag, exp_band)

    # Pediatric HDL (<=19): 45 -> low, 46 -> normal
    out_45 = classify_marker(Marker(name="HDL", value_text="45", value=45.0, unit="mg/dL", line_no=1), age=15)
    out_46 = classify_marker(Marker(name="HDL", value_text="46", value=46.0, unit="mg/dL", line_no=1), age=15)
    assert out_45.flag == "low"
    assert out_46.flag == "normal"

    # Pediatric triglycerides -> no_reference_for_age
    out_tg_kid = classify_marker(Marker(name="Triglycerides", value_text="120", value=120.0, unit="mg/dL", line_no=1), age=15)
    assert out_tg_kid.flag == "unknown"
    assert "no_reference_for_age" in out_tg_kid.issues

    # Adult triglycerides: 149 normal, 150 borderline high, 199 borderline high, 200 high
    for val, exp_flag, exp_band in [(149.0, "normal", ""), (150.0, "high", "borderline"), (199.0, "high", "borderline"), (200.0, "high", "")]:
        out = classify_marker(Marker(name="TG", value_text=str(val), value=val, unit="mg/dL", line_no=1), age=30)
        assert (out.flag, out.band) == (exp_flag, exp_band)


def test_printed_range_never_replaced_and_edge_guards() -> None:
    # Printed range wins over MedlinePlus for lipids
    m_printed = Marker(name="Total cholesterol", value_text="195", value=195.0, unit="mg/dL", reference_text="0 - 180", line_no=1)
    out_printed = classify_marker(m_printed, age=35, sex="male")
    assert out_printed.flag == "high"
    assert out_printed.range_source == "report"

    # Range unit mismatch
    m_unit_bad = Marker(name="Hemoglobin", value_text="14.5", value=14.5, unit="g/dL", reference_text="130 - 170 g/L", line_no=1)
    out_unit_bad = classify_marker(m_unit_bad)
    assert out_unit_bad.flag == "unknown"
    assert "unit_mismatch" in out_unit_bad.issues

    # Unparsed range
    m_unparsed = Marker(name="Hemoglobin", value_text="14.5", value=14.5, unit="g/dL", reference_text="see lab note", line_no=1)
    out_unparsed = classify_marker(m_unparsed)
    assert out_unparsed.flag == "unknown"
    assert "range_unparsed" in out_unparsed.issues

    # Sex-labeled printed range
    m_sex = Marker(name="Hemoglobin", value_text="12.5", value=12.5, unit="g/dL", reference_text="M: 13-17 F: 12-15", line_no=1)
    assert classify_marker(m_sex, sex="male").flag == "low"
    assert classify_marker(m_sex, sex="female").flag == "normal"
    assert "sex_required" in classify_marker(m_sex).issues

    # Aliases
    assert canonicalize_marker_name("Haemoglobin (Hb)") == "hemoglobin"
    assert canonicalize_marker_name("TLC") == "wbc"
    assert canonicalize_marker_name("PCV") == "hematocrit"
    assert canonicalize_marker_name("LDL-C") == "ldl"
