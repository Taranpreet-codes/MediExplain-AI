"""In-memory PDF parsing, number parsing, and deterministic line parser."""

from __future__ import annotations

import io
import re

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from src.schemas import Line, ParsedReport, RawMarker

MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 5
MIN_PAGE_CHARS = 20

KNOWN_MARKER_WORDS = (
    "hemoglobin",
    "haemoglobin",
    "hb",
    "hematocrit",
    "haematocrit",
    "pcv",
    "rbc",
    "red blood",
    "wbc",
    "white blood",
    "tlc",
    "leukocyte",
    "platelet",
    "mcv",
    "mch",
    "mchc",
    "rdw",
    "cholesterol",
    "ldl",
    "hdl",
    "triglyceride",
    "non-hdl",
    "esr",
)

_SKIP_PREFIXES = (
    "synthetic sample",
    "mediexplain synthetic",
    "patient:",
    "test result unit",
)

_RANGE_AT_END_RE = re.compile(
    r"\(\s*([^()]+?)\s*\)\s*$"
)
_VALUE_UNIT_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s\-/().]{1,45}?)\s+"
    r"(?P<val>(?:[0-9]+[?0-9.,]*|[<>]=?\s*[0-9.,]+))"
    r"(?:\s+(?P<unit>[A-Za-z%/µuμ][A-Za-z0-9/%µuμ.\-]*))?\s*$"
)
_NAME_ONLY_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s\-/().]{1,45}?)\s*$"
)


def parse_number(text: str | None) -> float | None:
    """Parse a numeric string into a float, returning None if blank or unparseable."""
    if text is None:
        return None
    cleaned = text.strip().replace(",", "")
    if not cleaned:
        return None
    if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", cleaned):
        return float(cleaned)
    return None


def classify_value_text(text: str | None) -> tuple[float | None, str | None]:
    """Return (float_value, issue_or_none) for a raw value_text string."""
    if text is None or not text.strip():
        return None, "missing"
    val = parse_number(text)
    if val is None:
        return None, "unreadable"
    return val, None


def is_candidate_line(text: str) -> bool:
    """Return True if a report line likely contains a lab marker row."""
    norm = re.sub(r"\s+", " ", text).strip()
    if not norm:
        return False
    lower = norm.lower()
    if any(lower.startswith(prefix) for prefix in _SKIP_PREFIXES):
        return False
    if any(word in lower for word in KNOWN_MARKER_WORDS):
        return True
    if re.search(r"\d", norm) and not lower.startswith("page "):
        return True
    return False


def parse_pdf_bytes(data: bytes) -> ParsedReport:
    """Parse PDF bytes in memory using pdfplumber (no OCR, no disk writes)."""
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(b"%PDF"):
        raise ValueError("Invalid file: uploaded bytes are not a valid %PDF document.")
    if len(data) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds maximum allowed size of {MAX_PDF_BYTES // (1024 * 1024)} MB.")

    try:
        with pdfplumber.open(io.BytesIO(bytes(data))) as pdf:
            if getattr(pdf.doc, "is_encrypted", False):
                raise ValueError("Encrypted PDFs are not supported.")
            num_pages = len(pdf.pages)
            if num_pages > MAX_PDF_PAGES:
                raise ValueError(f"PDF has {num_pages} pages, exceeding the limit of {MAX_PDF_PAGES} pages.")

            lines: list[Line] = []
            issues: list[str] = []
            line_no = 1
            for page_idx, page in enumerate(pdf.pages, start=1):
                raw_text = page.extract_text() or ""
                if len(raw_text.strip()) < MIN_PAGE_CHARS:
                    issues.append(f"page_{page_idx}_unreadable")
                    continue
                for raw_line in raw_text.splitlines():
                    cleaned = raw_line.strip()
                    if not cleaned:
                        continue
                    lines.append(Line(no=line_no, page=page_idx, text=cleaned))
                    line_no += 1

            return ParsedReport(lines=lines, pages=num_pages, issues=issues)
    except PDFPasswordIncorrect as exc:
        raise ValueError("Encrypted PDFs are not supported.") from exc
    except ValueError:
        raise
    except Exception as exc:
        if "password" in type(exc).__name__.lower() or "password" in str(exc).lower():
            raise ValueError("Encrypted PDFs are not supported.") from exc
        raise ValueError(f"Could not parse PDF: {exc}") from exc


def parse_candidate_lines(lines: list[Line]) -> list[RawMarker]:
    """Deterministically parse probable lab marker rows from numbered lines."""
    markers: list[RawMarker] = []
    for item in lines:
        if not is_candidate_line(item.text):
            continue
        text = re.sub(r"\s+", " ", item.text).strip()
        ref_text: str | None = None
        range_match = _RANGE_AT_END_RE.search(text)
        if range_match:
            candidate_ref = range_match.group(1).strip()
            if re.search(r"\d", candidate_ref):
                ref_text = candidate_ref
                text = text[: range_match.start()].strip()

        m = _VALUE_UNIT_RE.match(text)
        if m:
            markers.append(
                RawMarker(
                    name=m.group("name").strip(" :-\t"),
                    value_text=m.group("val").strip(),
                    unit=m.group("unit").strip() if m.group("unit") else None,
                    reference_text=ref_text,
                    line_no=item.no,
                )
            )
            continue

        if ref_text is not None:
            m_name = _NAME_ONLY_RE.match(text)
            if m_name:
                markers.append(
                    RawMarker(
                        name=m_name.group("name").strip(" :-\t"),
                        value_text=None,
                        unit=None,
                        reference_text=ref_text,
                        line_no=item.no,
                    )
                )
    return markers
