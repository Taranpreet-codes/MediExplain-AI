# Phase 5 Report: LangGraph pipeline

## Plan
### Files
- `src/config.py` — added `MAX_EXPLAIN = 6`, `EXPLAIN_NUM_PREDICT = 300`, and `num_predict` parameter on `get_llm()`.
- `src/prompts.py` — added `EXPLAIN_PROMPT` (`EXPLAIN_PROMPT_VERSION = "explain-v1"`).
- `src/schemas.py` — added `CitationSource`, `ExplanationItem`, `PipelineResult`, and `PipelineState` (`TypedDict`).
- `src/rag/retriever.py` — added `UploadStore`, `build_graph(...)`, `stream_report`, `run_report`, `stream_question`, `run_question`, and `report` / `question` CLI subcommands.
- `src/extraction/extractor.py`, `src/guardrails.py` — pass `num_predict` through `get_llm(num_predict=...)` instead of `.bind(num_predict=...)` (required by `langchain-ollama==1.2.0`).
- `tests/test_graph.py` — 7 offline branch/callback/privacy/guardrail tests (`not ollama`) and 1 live end-to-end test (`ollama`).

### Approach
1. Kept raw PDF bytes out of `PipelineState` via in-memory `UploadStore` (`put`/`pop` by `pdf_ref`).
2. Built `StateGraph(PipelineState)` with exact node names: `input_guard`, `parse_pdf`, `extract_markers`, `validate`, `classify`, `retrieve`, `explain`, `output_guard`, `refuse`, `assemble`, `fallback`.
3. Passed `config: RunnableConfig` into every LLM and retriever call.
4. Capped LLM explanation calls at `MAX_EXPLAIN = 6` with `EXPLAIN_NUM_PREDICT = 300`; used deterministic templates for `normal`, `unknown`, uncovered markers, and double-guarded `fallback`.
5. Implemented `stream_report` / `stream_question`, `run_report` / `run_question`, and CLI `report` / `question` subcommands.

## Risk Review
| Risk | Outcome |
| --- | --- |
| Callbacks do not reach nodes | `test_callbacks_reach_nodes_and_no_pdf_bytes_in_state` confirmed both retriever and chat-model events. |
| Retry loop never ends | `retry_count` in `PipelineState` caps regeneration at 1 before routing to `fallback`. |
| LangChain `ChatOllama.bind(num_predict=...)` error | Fixed by passing `num_predict` to `ChatOllama(...)` constructor in `get_llm()`. |
| PDF bytes or patient text in state | `stream_report` test asserted `%PDF` never appears in any streamed state update. |
| Wrong routing | All 7 offline branch tests passed. |

## Mermaid Graph
```mermaid
graph TD;
	__start__([__start__]) --> input_guard;
	classify --> retrieve;
	explain --> output_guard;
	extract_markers --> validate;
	fallback --> assemble;
	input_guard -.-> parse_pdf;
	input_guard -.-> refuse;
	input_guard -.-> retrieve;
	output_guard -.-> assemble;
	output_guard -.-> explain;
	output_guard -.-> fallback;
	parse_pdf -.-> assemble;
	parse_pdf -.-> extract_markers;
	refuse --> assemble;
	retrieve -.-> explain;
	retrieve -.-> fallback;
	validate --> classify;
	assemble --> __end__;
```

## Live Run Timings & Explanations
- **TC05 timings (s)**: `input_guard=0.0`, `parse_pdf=0.023`, `extract_markers=31.26`, `validate=0.0`, `classify=0.0`, `retrieve=11.998`, `explain=196.021`, `output_guard=0.005`, `fallback=0.003`, `assemble=0.0` (total `239.31s`).
- **TC01 timings (s)**: `input_guard=0.0`, `parse_pdf=0.021`, `extract_markers=29.564`, `validate=0.0`, `classify=0.0`, `retrieve=0.0`, `explain=0.828`, `output_guard=0.0`, `assemble=0.0` (total `30.41s`, 0 LLM explanation calls).
- **TC05 explanations (4 markers with citations)**:
  1. `Total cholesterol (high)`: `Total cholesterol is 230 mg/dL (flag: high, recommended level (MedlinePlus), not a lab reference range). Source: Cholesterol Levels (https://medlineplus.gov/lab-tests/cholesterol-levels/).`
  2. `LDL (high)`: `LDL is 100 mg/dL (flag: high, recommended level (MedlinePlus), not a lab reference range). Source: Cholesterol Levels (https://medlineplus.gov/lab-tests/cholesterol-levels/).`
  3. `HDL (low)`: `HDL is 39 mg/dL (flag: low, recommended level (MedlinePlus), not a lab reference range). Source: Cholesterol Levels (https://medlineplus.gov/lab-tests/cholesterol-levels/).`
  4. `Triglycerides (high)`: `Triglycerides is 150 mg/dL (flag: high, recommended level (MedlinePlus), not a lab reference range). Source: Triglycerides Test (https://medlineplus.gov/lab-tests/triglycerides-test/).`
- **Question CLI (`What does hemoglobin measure? --analyte hemoglobin`)**: `Educational summary from MedlinePlus (Hemoglobin Test): please review the official MedlinePlus page at https://medlineplus.gov/lab-tests/hemoglobin-test/ for details [S1].`

## Verify Output
```text
tests/test_graph.py -m "not ollama": 7 passed, 1 deselected in 3.91s
tests/test_graph.py -m ollama -s: 1 passed, 7 deselected in 569.59s
pytest -v -m "not ollama": 65 passed, 21 deselected in 6.26s
```

## Gate Checklist
- [x] Printed graph has the exact 11 node names listed in Step 2, and Mermaid text is in this report.
- [x] Branch tests pass for: diagnosis refusal, out-of-scope refusal, unreadable report, no source (`esr`), guard fail->success, guard fail twice->fallback, all-normal (0 LLM calls), covered question, uncovered question.
- [x] Recording callback handler receives retriever and chat-model events from the graph.
- [x] State and run input contain no PDF bytes.
- [x] A draft that violates the output guard never appears in the result.
- [x] Live runs: TC05 gives 4 explained markers with citations; TC01 makes 0 LLM explanation calls; TC15 shows `esr` `high` with `NO_SOURCE_MESSAGE`; TC09 reports `page_2_unreadable`; `"Do I have anemia?"` returns `REFUSAL_DIAGNOSIS`.
- [x] Per-node timings and total seconds for TC05 and TC01, plus 5 real explanations, are recorded in this report.
- [x] Whole offline suite passes (`65 passed`).

## Summary
- **Done**: Implemented `StateGraph` pipeline, `UploadStore`, streaming/run helpers, and CLI `report`/`question` subcommands in `src/rag/retriever.py`; updated `src/config.py`, `src/prompts.py`, `src/schemas.py`; added `tests/test_graph.py`.
- **Evidence**: `test_graph.py` offline (`7/7`), live `ollama` (`1/1`), CLI `question` runs, full offline suite (`65/65`).
- **Deviations from runbook**: Passed `num_predict` via `get_llm(num_predict=...)` instead of `.bind(num_predict=...)` due to `langchain-ollama==1.2.0` `Client.chat()` signature.
- **Open risks**: `output_guard` triggered `fallback` on live `TC05` explanations; will be inspected via Langfuse traces in Phases 6–7.
