# MediExplain AI — Performance & Reliability Log

## Pre-Phase-1 Baseline Measurements

Recorded in `docs/AUDIT_REPORT.md` (2026-12-18) on `AMD Ryzen 5 5600U` (`100% CPU`, `Balanced` power plan, AC charger, `qwen3:4b`, `num_ctx=8192`).

### Summary Metrics

| Metric | Baseline |
|---|---:|
| tc05 LLM calls | 9 |
| Total LLM execution time | 750.445 sec |
| Explanation execution time | 702.117 sec |
| Warm generation speed | 4.305 tokens/sec |
| Warm run 1 | 88.302 sec |
| Warm run 2 | 87.801 sec |
| Cold/overlapped run | 135.854 sec |

### Pre-Phase-1 `tc05_lipid_male35.pdf` Per-Call Breakdown

| Call # | Node / Marker | `num_predict` | `prompt_tok` | `out_tok` | Seconds | `done_reason` | Guard Outcome |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `extract_markers` | 384 | 234 | 197 | 48.328 | `stop` | Passed JSON grounding (4 markers) |
| 2 | `explain` #1: `Total cholesterol` | 300 | 1162 | 300 | 102.759 | `length` | Rejected (`output_guard`) |
| 3 | `explain` #1: `LDL` | 300 | 925 | 300 | 83.773 | `length` | Rejected (`output_guard`) |
| 4 | `explain` #1: `HDL` | 300 | 891 | 300 | 85.524 | `length` | Rejected (`output_guard`) |
| 5 | `explain` #1: `Triglycerides` | 300 | 951 | 300 | 90.735 | `length` | Rejected (`output_guard`) |
| 6 | `explain` #2: `Total cholesterol` | 300 | 1162 | 300 | 89.353 | `length` | Rejected -> `fallback_used=True` |
| 7 | `explain` #2: `LDL` | 300 | 925 | 300 | 82.201 | `length` | Rejected -> `fallback_used=True` |
| 8 | `explain` #2: `HDL` | 300 | 891 | 300 | 82.193 | `length` | Passed on retry (`used_llm=True`, leaked `"Hmm, the user wants..."`) |
| 9 | `explain` #2: `Triglycerides` | 300 | 951 | 300 | 85.579 | `length` | Rejected -> `fallback_used=True` |

---

## Phase 1 Before/After Comparison

### Model Comparison (`EXPLAIN_PROMPT` on `LDL`, `num_predict=300`, `reasoning=False`)

| Model Tag | Latency (s) | Prompt Tok | Output Tok | `done_reason` | Guardrail Violations | Decision |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `qwen3:4b` | 68.679 | 284 | 300 | `length` | `thinking_preamble`, `banned_phrase:you have`, `ungrounded_number:120,118` | Retained (passes Step 1 `unit` extraction) |
| `qwen3:4b-instruct` | 36.081 | 282 | 85 | `stop` | `[]` | **Rejected** (dropped `"unit": "mg/dL"` on all 4 `tc05` markers in Step 1) |

Prompt-level alternatives tested on `qwen3:4b`:
- `/no_think` suffix: `55.595s`, `300` tokens (`length`), still emitted `"Hmm, the user wants..."` (`thinking_preamble`).
- `assistant_prefill`: `58.838s`, `300` tokens (`length`), eliminated `"Hmm,"` preamble but hit `ungrounded_number` at token limit.

### `tc05_lipid_male35.pdf` (`--age 35 --sex male`) Before vs. After Phase 1

| Metric | Pre-Phase-1 Baseline | Phase 1 After | Notes |
|---|---:|---:|---|
| Selected model tag | `qwen3:4b` | `qwen3:4b` | `qwen3:4b-instruct` rejected on Step 1 `unit_missing` |
| tc05 LLM calls | 9 | 9 | 1 extraction + 4 initial explain + 4 correction-retry explain |
| Identical-prompt retries | 4 | 0 | Retries now inject `CORRECTION REQUIRED (<violations>)` (`retry_prompt != original_prompt`) |
| Total wall time (`run_report`) | 750.445s (LLM only) | 631.705s | `extract_markers`: `40.970s` LLM (`42.306s` node) |
| Explain LLM execution time | 702.117s | 569.921s | Calls 2–9 sum (`249.849s` final `explain_node` pass) |
| Final user-visible preamble leaks | 1 (`HDL`) | **0** | `thinking_preamble` rejected by `check_output()` |
| Step 1 `smoke_test` JSON validity | 5/5 PASS | **5/5 PASS** | `3.89–4.62 tok/s` (`7.58–9.00s` per call) |
| Offline `pytest -q -m "not ollama"` | 77 passed | **82 passed** | 21 `@pytest.mark.ollama` deselected |
