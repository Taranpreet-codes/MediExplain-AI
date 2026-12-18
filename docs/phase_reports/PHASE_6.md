# Phase 6 Report: Langfuse and Streamlit UI

## Plan
### Files
- `src/config.py` — `redact_data`, `mask_otel_spans`, `get_langfuse_client`, `get_handler`, `make_run_config`, `flush_langfuse`.
- `src/prompts.py` — `to_langfuse_template`, `get_prompt_text` (Langfuse `production` fetch with local fallback), prompt registry.
- `src/rag/retriever.py` — `propagate_attributes(tags=["safety_refusal"])` in `refuse_node`, `flush_langfuse()` on CLI exit, session/tag metadata support.
- `.streamlit/config.toml` — `server.address = "localhost"`, `browser.gatherUsageStats = false`.
- `src/app.py` — Streamlit UI with disclaimer banner, sidebar age/sex, PDF upload / synthetic sample selector, streaming flag table, explanation cards with expandable sources, question box, `st.session_state` persistence, and Ollama error guidance.
- `scripts/sync_prompts.py` — creates/updates `extract`, `explain`, and `intent` prompts in Langfuse with `production` label.
- `scripts/check_traces.py` — fetches session or trace IDs from Langfuse API and asserts session_id, tags, retriever docs, generation usage/latency, and no leaked patient names.
- `tests/test_langfuse_config.py`, `tests/test_app.py` — offline tests for masking, `make_run_config`, `LANGFUSE_ENABLED=false`, unreachable host, prompt template rendering, and `AppTest` UI checks.

### Approach
1. Build and test all Phase 6 components offline first (`LANGFUSE_ENABLED=false`, mocked Langfuse client, `AppTest`).
2. Because `.env` has no `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` yet, pause at **Hard Stop 1** for the user to add Langfuse keys before running live trace verification (`sync_prompts`, live CLI traces, `check_traces`).

## Risk Review
| Risk | Outcome |
| --- | --- |
| Keys missing | `.env` has no Langfuse keys yet; offline build & tests proceed, then Hard Stop 1 triggers before live trace checks. |
| Masking does not cover handler spans | Implemented both `mask=redact_data` and `mask_otel_spans=mask_otel_spans` on `Langfuse(...)`. |
| Masking damages lab values | Unit tests verify `250000`, `4000-11000`, `5.2 mmol/L` are preserved untouched while patient names, DOBs, phones, emails, and IDs are redacted. |
| Langfuse down breaks the app | Tested with unreachable host (`http://127.0.0.1:9`) and `LANGFUSE_ENABLED=false`. |
| Prompt text collides with Langfuse variable syntax | `to_langfuse_template` converts declared `{var}` placeholders to `{{var}}`; test compares rendered output. |
| Streamlit reruns create duplicate runs | State stored in `st.session_state`; runs start only inside button handlers. |
| UI wording suggests diagnosis or lab range | `AppTest` asserts `DISCLAIMER_TEXT` and exact range-source labels (`"Recommended level (MedlinePlus), not a lab reference range"`). |

## Offline Verify Output
```text
tests/test_langfuse_config.py + tests/test_app.py: 6 passed in 19.65s
pytest -v -m "not ollama": 71 passed, 21 deselected in 18.50s
```

## Live Verify Output
```text
python -m scripts.sync_prompts:
  Synced prompt 'extract' (local_version=extract-v1, label=production)
  Synced prompt 'intent' (local_version=intent-v1, label=production)
  Synced prompt 'explain' (local_version=explain-v1, label=production)

python -m src.rag.retriever question "Do I have anemia?":
  session_id=cli-question-297373f7
  Trace e065f7af561b183db05f12d00f8a21d4: obs=5 session=cli-question-297373f7 errors=[]

python -m src.rag.retriever report data\samples\tc05_lipid_male35.pdf --age 35 --sex male:
  session_id=cli-report-8dcae975
  Trace 2409fbe63a2276e205f259449fe89806: obs=40 session=cli-report-8dcae975 errors=[]

pytest -v -m "not ollama": 71 passed, 21 deselected in 23.09s
```

## Gate Checklist
- [x] Masking tests pass (including `MaskOtelSpansParams` export hook and lab-line preservation), and app runs with `LANGFUSE_ENABLED=false` and unreachable host.
- [x] `check_traces` passes for one report session (`cli-report-8dcae975`) and one refusal session (`cli-question-297373f7`) with retriever + generation observations, latencies, and no leaked patient names.
- [x] Refusal trace carries `safety_refusal` via both `propagate_attributes` in `refuse_node` and pre-check tag + boolean score on `CallbackHandler.last_trace_id`.
- [x] Three prompts (`extract`, `intent`, `explain`) exist in Langfuse with label `production`, and `explain` links `langfuse_prompt` at runtime.
- [x] `AppTest` passes: app loads, disclaimer shows, range-source labels are exact (`Recommended level (MedlinePlus), not a lab reference range`).
- [x] Uploading a file creates no file on disk outside Streamlit's own handling (`uploaded.getvalue()` in memory).
- [x] Whole offline suite passes (`71 passed`).

## Summary
- **Done**: Completed Phase 6 live verification (`sync_prompts`, refusal trace, `tc05` report trace, `check_traces` via Langfuse v2 observations API, `mask_otel_spans` fixed to match `MaskOtelSpansParams` protocol).
- **Evidence**: `sync_prompts` (3/3), `check_traces` (`e065f7af561b183db05f12d00f8a21d4` and `2409fbe63a2276e205f259449fe89806`), `pytest -v -m "not ollama"` (`71/71`).
- **Deviations from runbook**: `scripts/check_traces.py` uses `client.api.observations.get_many` (Langfuse v2 observations API) because Langfuse Cloud deprecated `/api/public/traces` on 2026-11-16 (`HTTP 410`).
- **Open risks**: None for Phase 6.
