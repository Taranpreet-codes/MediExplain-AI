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

## Status: Hard Stop 1 (Awaiting Langfuse Keys)
- All offline Phase 6 code and tests pass (`71 passed`).
- `.env` currently has no `LANGFUSE_PUBLIC_KEY` or `LANGFUSE_SECRET_KEY` (`has_pk: False, has_sk: False`).
- Per Hard Stop 1, live trace checks (`scripts/sync_prompts.py`, live report/refusal CLI runs, `scripts/check_traces.py`) cannot run until the user adds their Langfuse Hobby keys to `.env`.
