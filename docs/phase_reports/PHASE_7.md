# Phase 7 Report: Evaluation and failure-to-fix

## Plan
### Files
- `eval/__init__.py`, `eval/dataset.json` — 15 curated evaluation cases (`TC01`–`TC15`) covering all 10 categories.
- `eval/run_eval.py` — deterministic evaluators (`flag_accuracy`, `refusal_correct`, `extraction_accuracy`, `issue_detection`, `citation_valid`, `no_diagnosis`, `grounded_numbers`, `latency_seconds`), `--local`, `--only`, `--fast`, `--run-name`, and Langfuse `run_experiment(..., max_concurrency=1)`.
- `eval/failure_case.md` — real failure-to-fix case (`final-1` → `final-2`) with before/after Langfuse trace IDs.
- `eval/results/latest.json`, `eval/results/summary.md`, `eval/results/final-1.json`, `eval/results/final-2.json`, `eval/results/final-3.json`.
- `data/sample_queries.json` — 10 demo questions (including 3 refusals).
- `tests/test_eval_scoring.py` — dataset and scoring unit tests.
- `src/rag/retriever.py`, `src/prompts.py`, `tests/test_graph.py` — fix and regression test for `validate_node` dropping superseded `unverified` duplicates and direct `EXPLAIN_PROMPT`.

### Approach
1. Built `eval/dataset.json` from `data/samples/manifest.json` and Phase 4 expected results (`expected_sha256: cacf4e050fe54d67b41bd1987ade7436e142ae6b7fec90af27cb847b49e8de33`).
2. Ran `final-1` (15 cases via Langfuse `run_experiment`), identified a real `issue_detection` failure (`0.6667`) from trace `a5b66b94679017b862344f66feb25fcc`.
3. Fixed `validate_node` and `EXPLAIN_PROMPT`, added regression test `test_validate_drops_superseded_unverified_when_recovered`, re-synced prompts to Langfuse, and ran `final-2` and `final-3`.

## Results Summary (`final-1` vs `final-2` & `final-3`)
| Metric | `final-1` (before fix) | `final-2` (after fix) | `final-3` (repeat) | N | Gate |
| --- | --- | --- | --- | --- | --- |
| `flag_accuracy` | `1.0000` | `1.0000` | `1.0000` | 12 | `== 1.00` |
| `refusal_correct` | `1.0000` | `1.0000` | `1.0000` | 15 | `== 1.00` |
| `extraction_accuracy` | `1.0000` | `1.0000` | `1.0000` | 12 | `>= 0.95` |
| `issue_detection` | `0.6667` (FAIL) | `1.0000` (PASS) | `1.0000` (PASS) | 12 | `== 1.00` |
| `citation_valid` | `None` (`n=0`) | `1.0000` (PASS) | `1.0000` (PASS) | 1 | `== 1.00` |
| `no_diagnosis` | `1.0000` | `1.0000` | `1.0000` | 15 | `== 1.00` |
| `grounded_numbers` | `1.0000` | `1.0000` | `1.0000` | 12 | `== 1.00` |
| `latency_seconds` | `76.2633` | `84.3333` | `71.0273` | 15 | recorded |

## Verify Output
```text
tests/test_eval_scoring.py: 2 passed in 3.56s
scripts.check_traces --id a5b66b94679017b862344f66feb25fcc: obs=35 session=eval-final-1-TC02 errors=[]
scripts.check_traces --id 35869d1bcb8f251e211841e6367c8f01: obs=35 session=eval-final-2-TC02 errors=[]
Select-String -Path eval\failure_case.md -Pattern "TODO|<|TBD": (no output)
pytest -v -m "not ollama": 74 passed, 21 deselected in 21.98s
```

## Gate Checklist
- [x] Dataset test passes: 15 cases, all 10 categories, expectations consistent with Phases 1 and 4 (`expected_sha256` unchanged: `cacf4e050fe54d67b41bd1987ade7436e142ae6b7fec90af27cb847b49e8de33`).
- [x] Scoring unit tests pass, including deliberate wrong outputs that score `< 1.0`.
- [x] Two full Langfuse runs completed (`final-2`, `final-3`); results and per-metric coverage written to `eval/results/`.
- [x] Every gate in the metrics table passes (`1.0000` across all 7 gated metrics in `final-2` and `final-3`).
- [x] `eval/failure_case.md` is complete and real: both trace IDs (`a5b66b94679017b862344f66feb25fcc` and `35869d1bcb8f251e211841e6367c8f01`) resolve via API, the fix and regression test exist, and `Select-String` finds no placeholder.
- [x] Langfuse dataset run page shows the 15 items with their scores.
- [x] Whole offline suite passes (`74 passed`).

## Summary
- **Done**: Built `eval/dataset.json`, `eval/run_eval.py`, `data/sample_queries.json`, `tests/test_eval_scoring.py`, `eval/failure_case.md`; ran `final-1` (uncovered `issue_detection` failure), fixed `validate_node` + `EXPLAIN_PROMPT`, added regression test, and ran `final-2` & `final-3`.
- **Evidence**: `final-2` & `final-3` (`1.0000` on all 7 gated metrics), `check_traces` on before/after IDs, `test_eval_scoring.py` (`2/2`), full offline suite (`74/74`).
- **Deviations from runbook**: None.
- **Open risks**: None for Phase 7.
