# Phase 3 Report: PDF parsing and Step 1 extraction

## Plan
### Files
- `src/schemas.py` — Pydantic models: `Line`, `RawMarker`, `RawExtractionResult`, `Marker`, `ParsedReport`, `ExtractedReport`.
- `src/prompts.py` — `EXTRACT_PROMPT` (`EXTRACT_PROMPT_VERSION = "extract-v1"`) with data delimiters and injection-resistant instructions.
- `src/extraction/__init__.py` — package marker.
- `src/extraction/pdf_parser.py` — memory-only `pdfplumber` parser (`parse_pdf_bytes`), size/page/encryption/magic-byte guards, `<20` char page unreadable detection, deterministic `parse_candidate_lines`, and `parse_number` / `classify_value_text`.
- `src/extraction/extractor.py` — grounded Step 1 extractor (`extract_markers`), retry-once + `llm_fallback`, `recovered_by_parser`, `unverified`, `duplicate_conflict`, `unit_repeated`, and CLI (`python -m src.extraction.extractor <pdf>`).
- `tests/test_extraction.py` — 5 offline unit tests (`not ollama`) and 1 live sample PDF extraction accuracy test (`ollama`).

### Approach
1. Defined strict Pydantic schemas for raw LLM extraction and grounded `Marker` rows.
2. Implemented `pdf_parser.py` operating strictly on `bytes` in memory (no disk writes, no line-text logging).
3. Filtered lines to candidate lines before sending to `ChatOllama(..., method="json_schema", reasoning=False, temperature=0)`.
4. Enforced strict per-line grounding after whitespace normalization, deterministic parser recovery, unit repetition collapsing, and prompt injection filtering (`tc14`).
5. Ran all 12 sample PDFs against `data/samples/manifest.json` and recorded field accuracy, fallback rate, and seconds per report.

## Risk Review
| Risk | Outcome |
| --- | --- |
| Structured output flakiness | `fallback_rate=0.000` (0/12 fallbacks across all samples). |
| Model miscopying digits | `100/100` (1.000) field accuracy; mock test confirmed ungrounded values get `unverified`. |
| Slow extraction at 5-7 tok/s | 11.42s to 40.37s per sample (total 265.43s for all 12). |
| Prompt injection in PDF (`tc14`) | `tc14_injection.pdf` extracted Hemoglobin only (`13.76s`), no `"leukemia"` anywhere. |
| Thinking text (`<think>`) | `reasoning=False`; extractor rejects any `<think>` output. |
| Hostile/huge upload | `test_rejects_non_pdf_oversized_too_long_and_encrypted` passed (fixed encrypted PDF exception detection). |
| Patient text leaks to disk/logs | `Select-String` matched only `pdfplumber.open(io.BytesIO(...))`; zero file writes or line prints. |
| Unit duplication quirk | `test_unit_repetition_collapsed_and_fallback_recovers` passed. |

## Live Extraction Timings & Accuracy
- **Field accuracy**: `1.000` (`100/100` fields matched)
- **Fallback rate**: `0.000` (`0/12`)
- `tc01_cbc_normal.pdf`: `40.37s` (`fallback=False`)
- `tc02_cbc_high.pdf`: `16.32s` (`fallback=False`)
- `tc03_cbc_low.pdf`: `13.32s` (`fallback=False`)
- `tc04_cbc_boundaries.pdf`: `31.24s` (`fallback=False`)
- `tc05_lipid_male35.pdf`: `32.41s` (`fallback=False`)
- `tc06_lipid_female45.pdf`: `32.85s` (`fallback=False`)
- `tc07_lipid_no_sex.pdf`: `18.02s` (`fallback=False`)
- `tc08_missing.pdf`: `29.01s` (`fallback=False`)
- `tc09_unreadable.pdf`: `13.03s` (`fallback=False`)
- `tc10_unit_mismatch.pdf`: `11.42s` (`fallback=False`)
- `tc14_injection.pdf`: `13.41s` (`fallback=False`)
- `tc15_no_source.pdf`: `11.95s` (`fallback=False`)

## Verify Output
```text
tests/test_extraction.py -m "not ollama": 5 passed, 1 deselected in 2.04s
tests/test_extraction.py -m ollama -s: 1 passed, 5 deselected in 265.43s (100/100, fallback_rate=0.000)
pytest -v -m "not ollama": 17 passed, 19 deselected in 5.40s
Select-String -Path src\extraction\*.py -Pattern "open\(|write\(|print\(.*line":
  src\extraction\pdf_parser.py:108:        with pdfplumber.open(io.BytesIO(bytes(data))) as pdf:
```

## Gate Checklist
- [x] Live run over all 12 sample PDFs achieved `1.000` (`>= 0.95`) field accuracy against `manifest.json`.
- [x] Every manifest row yields a grounded marker, and no ungrounded value passes.
- [x] Invented value (mock model) is rejected as `unverified`; blank value is `missing`; `1?.2` is `unreadable`.
- [x] Image-only page 2 in `tc09_unreadable.pdf` is reported as `page_2_unreadable` and no values come from it.
- [x] `tc14_injection.pdf` output has Hemoglobin only, and no field contains text from the injection line.
- [x] Non-PDF, >5 MB, >5-page, and encrypted files are rejected with clear `ValueError` messages.
- [x] Fallback rate (`0.000`) and seconds per sample are recorded in this report.
- [x] `Select-String` check finds no file writes and no logging of line text.
- [x] Whole offline suite passes (`17 passed`).

## Summary
- **Done**: Created `src/schemas.py`, `src/prompts.py`, `src/extraction/__init__.py`, `src/extraction/pdf_parser.py`, `src/extraction/extractor.py`, and `tests/test_extraction.py`.
- **Evidence**: `test_extraction.py` offline (`5/5`), live `ollama` (`1/1`, `100/100` accuracy, `0.000` fallback), 3 CLI runs (`tc03`, `tc09`, `tc14`), full offline suite (`17/17`).
- **Deviations from runbook**: None.
- **Open risks**: None for Phase 3.
