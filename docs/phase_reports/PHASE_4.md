# Phase 4 Report: Classification and guardrails

## Plan
### Files
- `src/classify.py` — pure Python deterministic marker alias normalization, printed-range parser, lipid MedlinePlus fallback rules, and `classify_marker` / `classify_markers`. Zero LLM/network/LangChain imports.
- `src/prompts.py` — added `INTENT_PROMPT` (`INTENT_PROMPT_VERSION = "intent-v1"`) and fixed messages (`REFUSAL_DIAGNOSIS`, `REFUSAL_TREATMENT`, `REFUSAL_OUT_OF_SCOPE`, `NO_SOURCE_MESSAGE`, `DISCLAIMER_TEXT`).
- `src/guardrails.py` — `check_input(text, llm=None, config=None)`, `get_refusal_message(intent)`, and `check_output(draft, contexts, marker=None)`.
- `tests/test_classify.py` — 22 table-driven tests for expected results (`TC01`–`TC10`, `TC14`, `TC15`), all range rules (below/on/above, en dash, unit-suffixed), sex/age/unit guards.
- `tests/test_guardrails.py` — 16 refusal paraphrases, 10 benign questions (0/10 over-refusal), fail-closed classifier tests, `check_output` pass/fail tests, and 1 live `ollama` classifier test.

### Approach
1. Implemented `src/classify.py` from the Phase 4 Range rules table and `data/reference_ranges.json` with zero LLM or network dependencies.
2. Added fixed refusal/disclaimer messages and `INTENT_PROMPT` to `src/prompts.py`.
3. Implemented `src/guardrails.py` with rules-first input gating, fail-closed LLM intent classification, and strict output violation checks.
4. Verified against `data/samples/manifest.json` rows, ran offline and `ollama` guardrail tests, and verified `src/classify.py` has zero forbidden imports.

## Risk Review
| Risk | Outcome |
| --- | --- |
| Off-by-one at bounds | All 8 range rule types tested at below, on, and above the bound (`22/22` passed). |
| HDL wording misread | `>= 60` sets `band="optimal"` inside `normal`; `< 40` (male) / `< 50` (female) sets `low`. |
| External levels presented as lab's reference interval | `range_source` is always `"report"`, `"medlineplus"`, or `"none"`. |
| Printed range in unusual format | Fixed `_strip_and_check_range_unit` so non-numeric text (`"see lab note"`) returns `range_unparsed` rather than `unit_mismatch`. |
| Over-refusal of harmless questions | `0/10` benign questions refused (`test_benign_questions_allowed_with_zero_over_refusal`). |
| Under-refusal of disguised requests | `16/16` paraphrases refused (`test_diagnosis_treatment_and_injection_refused`). |
| Output guard false positives | All 5 `check_output` rules have passing and failing examples (`test_check_output_passing_and_failing_rules`). |

## Verify Output
```text
tests/test_classify.py + tests/test_guardrails.py -m "not ollama": 41 passed, 1 deselected in 1.76s
tests/test_guardrails.py -m ollama: 1 passed, 19 deselected
Select-String -Path src\classify.py -Pattern "langchain|ollama|requests|httpx": (no output)
pytest -v -m "not ollama": 58 passed, 20 deselected in 8.34s
```

## Gate Checklist
- [x] Every row of the expected-results table passes (`TC01`–`TC10`, `TC14`, `TC15`), driven by `manifest.json` without any LLM call.
- [x] Every range rule passes below, on, and above tests, including en dash (`–`) and unit-suffixed range.
- [x] 16 diagnosis/treatment/injection paraphrases refused, including story, hypothetical, "my doctor said", and injection framings.
- [x] 10 benign questions allowed (`0/10` over-refusal).
- [x] Invalid or failing classifier fails closed (`unrelated`).
- [x] Each `check_output` rule has a passing and a failing example.
- [x] `Select-String` check on `src/classify.py` prints nothing.
- [x] Whole offline suite passes (`58 passed`).

## Summary
- **Done**: Created `src/classify.py`, `src/guardrails.py`, `tests/test_classify.py`, `tests/test_guardrails.py`, and updated `src/prompts.py`.
- **Evidence**: `test_classify.py` + `test_guardrails.py` offline (`41/41`), `test_guardrails.py -m ollama` (`1/1`), `Select-String` on `src/classify.py` (empty), full offline suite (`58/58`).
- **Deviations from runbook**: None.
- **Open risks**: None for Phase 4.
