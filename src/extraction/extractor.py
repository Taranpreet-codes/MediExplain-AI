"""Step 1 grounded lab marker extraction using ChatOllama structured output."""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

from langchain_core.runnables import RunnableConfig

from src.config import get_llm
from src.extraction.pdf_parser import (
    classify_value_text,
    is_candidate_line,
    parse_candidate_lines,
    parse_pdf_bytes,
)
from src.prompts import EXTRACT_PROMPT
from src.schemas import ExtractedReport, Line, Marker, ParsedReport, RawExtractionResult, RawMarker


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _collapse_repeated_unit(raw: RawMarker) -> tuple[str | None, str | None, bool]:
    """Collapse duplicated unit tokens (e.g., 'g/dL g/dL' or value_text ending with unit)."""
    unit = _norm(raw.unit) if raw.unit else None
    val = _norm(raw.value_text) if raw.value_text else None
    repeated = False

    if unit:
        tokens = unit.split()
        if len(tokens) == 2 and tokens[0] == tokens[1]:
            unit = tokens[0]
            repeated = True
    if val and unit and val.endswith(f" {unit}"):
        val = val[: -len(unit)].strip()
        repeated = True

    return val, unit, repeated


def _is_grounded_on_line(raw: RawMarker, line_map: dict[int, str]) -> bool:
    """Verify every non-empty field of raw appears on its cited line_no."""
    line_text = line_map.get(raw.line_no)
    if line_text is None:
        return False
    norm_line = _norm(line_text)

    if not raw.name or _norm(raw.name) not in norm_line:
        return False
    if raw.value_text is not None and _norm(raw.value_text):
        if _norm(raw.value_text) not in norm_line:
            return False
    if raw.unit is not None and _norm(raw.unit):
        if _norm(raw.unit) not in norm_line:
            return False
    if raw.reference_text is not None and _norm(raw.reference_text):
        ref_clean = _norm(raw.reference_text).strip("()")
        if ref_clean and ref_clean not in norm_line:
            return False
    return True


def _invoke_structured_llm(
    candidate_lines: list[Line],
    llm: object | None = None,
    config: RunnableConfig | None = None,
) -> tuple[list[RawMarker] | None, bool]:
    """Call ChatOllama with json_schema, retrying once on invalid JSON/parse failure."""
    if not candidate_lines:
        return [], False

    lines_block = "\n".join(f"{ln.no}: {ln.text}" for ln in candidate_lines)
    prompt = EXTRACT_PROMPT.format(lines_block=lines_block)
    num_predict = max(256, min(1024, len(candidate_lines) * 96))

    model = llm or get_llm()
    if hasattr(model, "bind"):
        try:
            model = model.bind(num_predict=num_predict)
        except Exception:
            pass
    structured = model.with_structured_output(RawExtractionResult, method="json_schema", include_raw=True)

    for _attempt in range(2):
        try:
            result = structured.invoke(prompt, config=config)
            raw_msg = result.get("raw") if isinstance(result, dict) else None
            raw_content = getattr(raw_msg, "content", "") or ""
            if "<think>" in str(raw_content):
                continue
            parsed = result.get("parsed") if isinstance(result, dict) else None
            err = result.get("parsing_error") if isinstance(result, dict) else None
            if err is None and isinstance(parsed, RawExtractionResult):
                return parsed.markers, False
        except Exception:
            continue

    return None, True


def extract_markers(
    parsed_report: ParsedReport,
    *,
    llm: object | None = None,
    config: RunnableConfig | None = None,
) -> ExtractedReport:
    """Run Step 1 extraction, grounding, deterministic recovery, and issue tagging."""
    t0 = time.perf_counter()
    report_issues = list(parsed_report.issues)
    candidate_lines = [ln for ln in parsed_report.lines if is_candidate_line(ln.text)]
    line_map = {ln.no: ln.text for ln in parsed_report.lines}

    parser_rows = parse_candidate_lines(parsed_report.lines)
    llm_rows, failed_llm = _invoke_structured_llm(candidate_lines, llm=llm, config=config)

    fallback_used = False
    if failed_llm or llm_rows is None:
        fallback_used = True
        if parser_rows:
            report_issues.append("llm_fallback")
            raw_candidates = list(parser_rows)
        else:
            report_issues.append("extraction_failed")
            return ExtractedReport(
                markers=[],
                issues=report_issues,
                fallback_used=True,
                elapsed_s=round(time.perf_counter() - t0, 2),
            )
    else:
        raw_candidates = list(llm_rows)

    markers: list[Marker] = []
    covered_lines: set[int] = set()

    for raw in raw_candidates:
        val_text, unit_text, unit_repeated = _collapse_repeated_unit(raw)
        normalized_raw = RawMarker(
            name=_norm(raw.name),
            value_text=val_text,
            unit=unit_text,
            reference_text=_norm(raw.reference_text).strip("()") if raw.reference_text else None,
            line_no=raw.line_no,
        )
        issues: list[str] = []
        if unit_repeated:
            issues.append("unit_repeated")

        grounded = _is_grounded_on_line(normalized_raw, line_map)
        if not grounded:
            issues.append("unverified")
            markers.append(Marker(**normalized_raw.model_dump(), issues=issues))
            continue

        covered_lines.add(normalized_raw.line_no)
        num_val, val_issue = classify_value_text(normalized_raw.value_text)
        if val_issue is not None:
            issues.append(val_issue)

        markers.append(
            Marker(
                **normalized_raw.model_dump(),
                value=num_val,
                issues=issues,
            )
        )

    # Recover any candidate row missed by the LLM
    if not fallback_used:
        for p_row in parser_rows:
            if p_row.line_no not in covered_lines:
                num_val, val_issue = classify_value_text(p_row.value_text)
                issues = ["recovered_by_parser"]
                if val_issue is not None:
                    issues.append(val_issue)
                markers.append(
                    Marker(
                        **p_row.model_dump(),
                        value=num_val,
                        issues=issues,
                    )
                )

    # Flag duplicate markers with different values
    seen_values: dict[str, set[str]] = {}
    for m in markers:
        key = m.name.lower()
        seen_values.setdefault(key, set()).add(m.value_text or "")
    for m in markers:
        if len(seen_values.get(m.name.lower(), set())) > 1 and "duplicate_conflict" not in m.issues:
            m.issues.append("duplicate_conflict")

    return ExtractedReport(
        markers=markers,
        issues=report_issues,
        fallback_used=fallback_used,
        elapsed_s=round(time.perf_counter() - t0, 2),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Step 1 PDF parsing and marker extraction.")
    parser.add_argument("pdf", help="Path to a lab report PDF.")
    args = parser.parse_args()

    pdf_bytes = Path(args.pdf).read_bytes()
    parsed = parse_pdf_bytes(pdf_bytes)
    extracted = extract_markers(parsed)
    print(extracted.model_dump_json(indent=2))
    print(f"issues={extracted.issues} elapsed_s={extracted.elapsed_s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
