"""Deterministic lab marker alias normalization, range parsing, and classification.

Pure Python module: no LLM, no network, no LangChain imports.
"""

from __future__ import annotations

import re

from src.extraction.pdf_parser import parse_number
from src.schemas import Marker

MARKER_ALIASES: dict[str, str] = {
    "hb": "hemoglobin",
    "haemoglobin": "hemoglobin",
    "hemoglobin": "hemoglobin",
    "hemoglobin hb": "hemoglobin",
    "haemoglobin hb": "hemoglobin",
    "tlc": "wbc",
    "total leukocyte count": "wbc",
    "wbc": "wbc",
    "white blood count": "wbc",
    "white blood cell count": "wbc",
    "white blood cells": "wbc",
    "pcv": "hematocrit",
    "packed cell volume": "hematocrit",
    "hematocrit": "hematocrit",
    "haematocrit": "hematocrit",
    "hct": "hematocrit",
    "rbc": "rbc",
    "red blood cell count": "rbc",
    "red blood cells": "rbc",
    "erythrocytes": "rbc",
    "platelets": "platelets",
    "platelet count": "platelets",
    "plt": "platelets",
    "thrombocytes": "platelets",
    "mcv": "mcv",
    "mch": "mch",
    "mchc": "mchc",
    "rdw": "rdw",
    "total cholesterol": "total_cholesterol",
    "cholesterol": "total_cholesterol",
    "ldl": "ldl",
    "ldl c": "ldl",
    "ldl cholesterol": "ldl",
    "hdl": "hdl",
    "hdl c": "hdl",
    "hdl cholesterol": "hdl",
    "tg": "triglycerides",
    "trig": "triglycerides",
    "triglyceride": "triglycerides",
    "triglycerides": "triglycerides",
    "non hdl": "non_hdl",
    "non hdl cholesterol": "non_hdl",
}

LIPID_MARKERS = {"total_cholesterol", "ldl", "hdl", "triglycerides", "non_hdl"}

_SEX_SPLIT_RE = re.compile(
    r"(?:M(?:ale)?\s*[:\-]\s*(?P<m>[^;F]+?))\s+(?:F(?:emale)?\s*[:\-]\s*(?P<f>.+))",
    re.IGNORECASE,
)
_BETWEEN_RE = re.compile(
    r"^(?P<a>[+-]?\d+(?:\.\d+)?)\s*(?:-|–|—|\bto\b)\s*(?P<b>[+-]?\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)
_COMP_RE = re.compile(
    r"^(?P<op><=|>=|<|>|up\s+to)\s*(?P<x>[+-]?\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)
_UNIT_TOKEN_RE = re.compile(r"^[A-Za-z%/µuμ][A-Za-z0-9/%µuμ.\-]*$")


def canonicalize_marker_name(name: str) -> str | None:
    """Map a printed marker name to a canonical name, or None if unknown."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return MARKER_ALIASES.get(cleaned)


def _strip_and_check_range_unit(range_text: str, marker_unit: str | None) -> tuple[str, bool]:
    """Strip trailing unit token from range_text and detect unit mismatch."""
    text = re.sub(r"\s+", " ", range_text).strip().strip("()")
    tokens = text.split()
    if (
        len(tokens) >= 2
        and re.search(r"\d$", tokens[-2])
        and _UNIT_TOKEN_RE.match(tokens[-1])
        and tokens[-1].lower() not in {"to"}
    ):
        range_unit = tokens[-1]
        stripped = " ".join(tokens[:-1]).strip()
        if marker_unit and range_unit.lower() != marker_unit.strip().lower():
            return stripped, True
        return stripped, False
    return text, False


def _eval_printed_range(
    value: float,
    range_text: str,
    *,
    sex: str | None = None,
    marker_unit: str | None = None,
) -> tuple[str, float | None, float | None, str | None]:
    """Evaluate value against printed range_text.

    Returns (flag, low, high, issue_or_none).
    """
    text = re.sub(r"\s+", " ", range_text).strip().strip("()")

    sex_match = _SEX_SPLIT_RE.search(text)
    if sex_match:
        if not sex or sex.strip().lower() not in {"male", "female"}:
            return "unknown", None, None, "sex_required"
        text = sex_match.group("m").strip() if sex.strip().lower() == "male" else sex_match.group("f").strip()

    cleaned, mismatch = _strip_and_check_range_unit(text, marker_unit)
    if mismatch:
        return "unknown", None, None, "unit_mismatch"

    m_between = _BETWEEN_RE.match(cleaned)
    if m_between:
        low = float(m_between.group("a"))
        high = float(m_between.group("b"))
        if value < low:
            return "low", low, high, None
        if value > high:
            return "high", low, high, None
        return "normal", low, high, None

    m_comp = _COMP_RE.match(cleaned)
    if m_comp:
        op = re.sub(r"\s+", " ", m_comp.group("op").lower()).strip()
        x = float(m_comp.group("x"))
        if op == "<":
            return ("normal" if value < x else "high"), None, x, None
        if op in {"<=", "up to"}:
            return ("normal" if value <= x else "high"), None, x, None
        if op == ">":
            return ("normal" if value > x else "low"), x, None, None
        if op == ">=":
            return ("normal" if value >= x else "low"), x, None, None

    return "unknown", None, None, "range_unparsed"


def _eval_lipid_medlineplus(
    canonical: str,
    value: float,
    unit: str | None,
    age: int | None,
    sex: str | None,
) -> tuple[str, float | None, float | None, str, str | None]:
    """Evaluate lipid marker against MedlinePlus fallback rules.

    Returns (flag, low, high, band, issue_or_none).
    """
    if unit is None or not unit.strip():
        return "unknown", None, None, "", "unit_missing"
    if unit.strip().lower() != "mg/dl":
        return "unknown", None, None, "", "unit_mismatch"
    if age is None:
        return "unknown", None, None, "", "age_required"

    norm_sex = sex.strip().lower() if sex else None

    if canonical == "total_cholesterol":
        limit = 170.0 if age <= 19 else 200.0
        return ("normal" if value < limit else "high"), None, limit, "", None

    if canonical == "non_hdl":
        limit = 120.0 if age <= 19 else 130.0
        return ("normal" if value < limit else "high"), None, limit, "", None

    if canonical == "ldl":
        limit = 110.0 if age <= 19 else 100.0
        return ("normal" if value < limit else "high"), None, limit, "", None

    if canonical == "hdl":
        if age <= 19:
            return ("normal" if value > 45.0 else "low"), 45.0, None, "", None
        if norm_sex not in {"male", "female"}:
            return "unknown", None, None, "", "sex_required"
        low_bound = 40.0 if norm_sex == "male" else 50.0
        if value < low_bound:
            return "low", low_bound, None, "", None
        band = "optimal" if value >= 60.0 else ""
        return "normal", low_bound, None, band, None

    if canonical == "triglycerides":
        if age <= 19:
            return "unknown", None, None, "", "no_reference_for_age"
        if value < 150.0:
            return "normal", None, 150.0, "", None
        if value <= 199.0:
            return "high", None, 150.0, "borderline", None
        return "high", None, 150.0, "", None

    return "unknown", None, None, "", "no_range"


def classify_marker(
    marker: Marker,
    *,
    age: int | None = None,
    sex: str | None = None,
) -> Marker:
    """Deterministically classify a grounded Marker into normal/high/low/unknown."""
    issues = list(marker.issues)
    canonical = canonicalize_marker_name(marker.name)
    value = marker.value if marker.value is not None else parse_number(marker.value_text)

    blocked = {"unverified", "missing", "unreadable"}
    if any(b in issues for b in blocked) or value is None:
        return marker.model_copy(
            update={
                "canonical_name": canonical,
                "value": value,
                "low": None,
                "high": None,
                "flag": "unknown",
                "range_source": "none",
                "band": "",
                "issues": issues,
            }
        )

    if marker.reference_text and marker.reference_text.strip():
        flag, low, high, issue = _eval_printed_range(
            value,
            marker.reference_text,
            sex=sex,
            marker_unit=marker.unit,
        )
        if issue and issue not in issues:
            issues.append(issue)
        return marker.model_copy(
            update={
                "canonical_name": canonical,
                "value": value,
                "low": low,
                "high": high,
                "flag": flag,
                "range_source": "report",
                "band": "",
                "issues": issues,
            }
        )

    if canonical in LIPID_MARKERS:
        flag, low, high, band, issue = _eval_lipid_medlineplus(
            canonical,
            value,
            marker.unit,
            age,
            sex,
        )
        if issue and issue not in issues:
            issues.append(issue)
        return marker.model_copy(
            update={
                "canonical_name": canonical,
                "value": value,
                "low": low,
                "high": high,
                "flag": flag,
                "range_source": "medlineplus",
                "band": band,
                "issues": issues,
            }
        )

    if "no_range" not in issues:
        issues.append("no_range")
    return marker.model_copy(
        update={
            "canonical_name": canonical,
            "value": value,
            "low": None,
            "high": None,
            "flag": "unknown",
            "range_source": "none",
            "band": "",
            "issues": issues,
        }
    )


def classify_markers(
    markers: list[Marker],
    *,
    age: int | None = None,
    sex: str | None = None,
) -> list[Marker]:
    """Classify a list of Marker objects deterministically."""
    return [classify_marker(m, age=age, sex=sex) for m in markers]
