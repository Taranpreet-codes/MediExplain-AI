# MediExplain AI — Technical Audit Report

**Date:** 2026-12-18  
**Mode:** Read-only audit (only `docs/AUDIT_REPORT.md` and `docs/screenshots/ui_dashboard.png` added/updated).  
**Git HEAD:** `f3e3340` (`phase 9: final audit`), branch `main...origin/main` (pre-existing local edit: `M setup.ps1`).

---

## 1. Throughput Diagnosis

Phase 0 (`README.md`, `docs/FINAL_AUDIT.md`) recorded `5–7 tok/s`; this audit initially measured `0.32–2.62 tok/s` in `scripts.smoke_test` and `4.29–4.32 tok/s` warm in `run_plain_generation`.

### Live System & Ollama Evidence
- **Active model & processor (`ollama ps` during generation):**
  - `NAME`: `qwen3:4b` | `SIZE`: `3.9 GB` | `PROCESSOR`: **`100% CPU`** | `CONTEXT`: `8192` | `RUNNER`: `llamacpp`
- **Why GPU was not used (`ollama serve` startup log):**
  - `msg="dropping integrated GPU; to enable, set OLLAMA_IGPU_ENABLE=1" id=0 library=Vulkan compute=0.0 name=Vulkan0 description="AMD Radeon(TM) Graphics"`
  - `msg="inference compute" id=cpu library=cpu total="15.3 GiB" available="6.4 GiB"`
  - `llama-server` ran on CPU with `n_threads = 6 (n_threads_batch = 6) / 12` and `disabling mmap for llama-server load by default ... reason=cpu`.
- **Windows power plan, battery, CPU load & temperature:**
  - `powercfg /getactivescheme`: `381b4222-f694-41f0-9685-ff5bb260df2e (Balanced)` (`powercfg /list` shows only `Balanced` scheme present).
  - `Win32_Battery`: `BatteryStatus=2` (on AC charger), `EstimatedChargeRemaining=63%`.
  - `Win32_Processor`: `AMD Ryzen 5 5600U with Radeon Graphics` (6 cores / 12 logical processors); `LoadPercentage=18%` idle, **`97%`** during `qwen3:4b` generation.
  - `MSAcpi_ThermalZoneTemperature`: returned no WMI thermal zone output on this host.
- **Concurrent heavy processes (`Get-Process`):**
  - `chrome` (multiple processes: `865.9 MB`, `435.0 MB`, `410.3 MB`, `310.1 MB`, `238.8 MB`), `explorer` (`357.0 MB`), `MsMpEng` (`330.9 MB`), `language_server` (`326.8 MB`), `Antigravity` (`321.4 MB`), `Memory Compression` (`223.0 MB`).
- **Effective Ollama environment & `num_ctx`:**
  - From `ollama serve` config log: `OLLAMA_NUM_PARALLEL=0`, `OLLAMA_KEEP_ALIVE=5m0s`, `OLLAMA_CONTEXT_LENGTH=0`, `OLLAMA_VULKAN=true`, `OLLAMA_IGPU_ENABLE=` (unset), `OLLAMA_NUM_THREAD` (unset; defaulted to 6), `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY` unset in server process (though shell proxy requires `NO_PROXY="127.0.0.1,localhost"` for Python `httpx`/`ollama` clients to avoid `403 Port 11434 not allowed for HTTP`).
  - `src/config.py:80` sets `num_ctx=8192` on `ChatOllama` (allocating `3.9 GB` total model + KV cache in CPU RAM, out of `6.4 GiB` available).

### 3-Run `scripts.smoke_test.run_plain_generation()` Baseline (On Charger, No `pytest`)
Executed on AC charger (`Balanced` scheme, `chrome`/`Antigravity` still open as host IDE/browser):
- **Run 1:** `latency_s=135.854`, `prompt_tok=24`, `out_tok=379`, `tok_s=2.790`, `detail=len=1721` (overlapped/warm-up contention)
- **Run 2:** `latency_s=88.302`, `prompt_tok=24`, `out_tok=379`, `tok_s=4.292`, `detail=len=1721`
- **Run 3:** `latency_s=87.801`, `prompt_tok=24`, `out_tok=379`, `tok_s=4.317`, `detail=len=1721`
- **Warm mean (Runs 2–3):** `88.052s`, `4.305 tok/s` (all-3 mean: `103.986s`, `3.800 tok/s`).

### Recommended Host Settings to Change (Not Applied)
1. Set `$env:OLLAMA_IGPU_ENABLE="1"` before `ollama serve` to test Vulkan iGPU offload on `AMD Radeon(TM) Graphics`.
2. Set Windows Power Mode to **Best Performance** (Settings -> System -> Power & battery) while on AC charger.
3. Close memory-heavy background apps (`chrome` tabs) so `>6.4 GiB` RAM is free and `qwen3:4b` + KV cache avoid memory compression.
4. Set `$env:NO_PROXY="127.0.0.1,localhost"` in shells with an HTTP proxy.

---

## 2. Explain Step Analysis (`tc05_lipid_male35.pdf`, `--age 35 --sex male`)

### Per-Marker & Per-Call Breakdown (Instrumented `ChatOllama.invoke`)
Total LLM calls: **9** (`1` extraction + `8` explain calls; total LLM time `750.445s`, explain-only `702.117s`).

| Call # | Node / Marker | `num_predict` | `prompt_tok` | `out_tok` | Seconds | `done_reason` | Guard Outcome & Reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `extract_markers` | 384 | 234 | 197 | 48.328 | `stop` | Passed JSON grounding (all 4 markers) |
| 2 | `explain` #1: `Total cholesterol` | 300 | 1162 | 300 | 102.759 | `length` | **Rejected** (`output_guard`: preamble consumed 300 tokens before `[S#]` citation / hit length) |
| 3 | `explain` #1: `LDL` | 300 | 925 | 300 | 83.773 | `length` | **Rejected** (`output_guard`) |
| 4 | `explain` #1: `HDL` | 300 | 891 | 300 | 85.524 | `length` | **Rejected** (`output_guard`) |
| 5 | `explain` #1: `Triglycerides` | 300 | 951 | 300 | 90.735 | `length` | **Rejected** (`output_guard`) |
| 6 | `explain` #2: `Total cholesterol` | 300 | 1162 | 300 | 89.353 | `length` | **Rejected again** -> `fallback_used=True` (`len=188`) |
| 7 | `explain` #2: `LDL` | 300 | 925 | 300 | 82.201 | `length` | **Rejected again** -> `fallback_used=True` (`len=174`) |
| 8 | `explain` #2: `HDL` | 300 | 891 | 300 | 82.193 | `length` | **Passed on retry** (`used_llm=True, fallback_used=False`, `len=1224`, still began with `"Hmm, the user wants..."`) |
| 9 | `explain` #2: `Triglycerides` | 300 | 951 | 300 | 85.579 | `length` | **Rejected again** -> `fallback_used=True` (`len=184`) |

### `reasoning=False` Payload & Leakage Check
- **Does `reasoning=False` reach Ollama?** **Yes.** `.venv/Lib/site-packages/langchain_ollama/chat_models.py:805` sends `"think": kwargs.pop("reasoning", self.reasoning)` (`False`).
- **Where does thinking text appear?** `additional_kwargs` had **`has_ak_reasoning=False`** (`{}`) on all 9 calls and on the `run_plain_generation` probe (`task-125`). Instead of a separate `reasoning_content` field or `<think>` tags, `qwen3:4b` emitted chain-of-thought directly into `msg.content` (e.g., `"Hmm, the user wants a direct educational explanation..."`, `"Okay, the user is asking for a one-sentence explanation..."`).
- **Calls wasted by double retry:** **4 retry calls (`Calls 6–9`, `339.326s`, `1,200` tokens)** re-sent the exact same `temperature=0` prompt without passing `output_guard` violation feedback; 3 of 4 failed identically and fell back to templates (`257.133s` pure waste), and the 4th (`HDL`) passed `check_output` only while still leaking `"Hmm, the user wants..."`.

---

## 3. Required Audit Sections

### 3.1 Mandatory Requirements Matrix (16/16)

| # | Mandatory Requirement | Status | Evidence (Command / File) |
| --- | --- | --- | --- |
| 1 | Guardrailed Two-Step Extraction + RAG pipeline | **VERIFIED** | `src/rag/retriever.py`, `src/extraction/extractor.py`, `pytest -q -m "not ollama"` (`tests/test_graph.py`), live `tc05` report run |
| 2 | Step 1: markers parsed into structured JSON | **VERIFIED** | `src/schemas.py` (`RawMarker`, `Marker`), `src/extraction/extractor.py`, `src/extraction/pdf_parser.py` |
| 3 | Step 2: MedlinePlus retrieval & grounded explanations | **VERIFIED** | `src/rag/retriever.py search "What is LDL cholesterol?" --analyte ldl` (4 chunks, dist `0.2005–0.2363`), `eval/results/final-3.json` |
| 4 | No-diagnosis safety guardrail | **VERIFIED** | `src/guardrails.py` (`check_input`, `check_output`), `tests/test_guardrails.py`, `scripts/audit.py` |
| 5 | Ollama local LLM (~4B parameters) | **VERIFIED** | `src/config.py` (`qwen3:4b`), `scripts.smoke_test` (`8/8 PASS`) |
| 6 | Nomic embeddings through `OllamaEmbeddings` | **VERIFIED** | `src/config.py`, `src/rag/embeddings.py`, `scripts.smoke_test` (`embedding_query`: `dim=768`) |
| 7 | LangChain | **VERIFIED** | `src/config.py`, `src/rag/retriever.py`, `src/rag/ingest.py` (`langchain_ollama`, `langchain_chroma`, `langchain_core`) |
| 8 | LangGraph | **VERIFIED** | `src/rag/retriever.py` (`StateGraph(PipelineState)` with 11 nodes), `tests/test_graph.py` |
| 9 | Langfuse `CallbackHandler` | **VERIFIED** | `src/config.py:186` (`from langfuse.langchain import CallbackHandler`), `tests/test_langfuse_config.py` |
| 10 | Session IDs and metadata tags | **VERIFIED** | `src/config.py` (`make_run_config`), `src/rag/retriever.py` (`session_id=cli-report-...`), `src/app.py` |
| 11 | Automated evaluation (10–15 curated cases) | **VERIFIED** | `eval/dataset.json` (15 cases `TC01`–`TC15`), `eval/run_eval.py`, `eval/results/summary.md` (`final-3`) |
| 12 | Safety refusal testing | **VERIFIED** | `tests/test_guardrails.py`, `eval/results/final-3.json` (`refusal_correct=1.0`), `scripts/audit.py` |
| 13 | Exact normal, high, and low classification evaluation | **VERIFIED** | `src/classify.py` (pure Python), `tests/test_classify.py`, `eval/results/final-3.json` (`flag_accuracy=1.0`) |
| 14 | Documented failure-to-fix case | **VERIFIED** | `eval/failure_case.md` (`final-1` -> `final-2`, `issue_detection` `0.6667 -> 1.0000`) |
| 15 | Standardised GitHub repository | **VERIFIED** | `README.md`, `LICENSE`, `scripts/scan_repo.py` (`0 findings`), `tests/test_repo_hygiene.py` |
| 16 | 5 to 10 minute demo video | **NOT VERIFIED** | `docs/DEMO_SCRIPT.md` exists (human-only recording not yet verified/linked) |

### 3.2 Frontend / UI Findings (`src/app.py` & Live Browser Inspection)
Launched `streamlit run src/app.py --server.address localhost --server.port 8501` and inspected via browser (`docs/screenshots/ui_dashboard.png`):

![MediExplain AI Streamlit Dashboard](screenshots/ui_dashboard.png)

| Checklist Item | Status in `src/app.py` / Live UI | Gap / Finding |
| --- | --- | --- |
| Landing / dashboard | **Present** (`MediExplain AI` title, 2-column layout, `Optional Context` sidebar) | No summary KPI header or landing overview card |
| Upload with validation | **Present** (`st.file_uploader`, `max 5 MB / 5 pages`, empty-click error `"Please upload a PDF or select a SYNTHETIC sample first."`) | Streamlit uploader caption displays `200MB per file • PDF` despite app limit `5 MB` |
| Analysis progress | **Present** (`st.status("Running MediExplain pipeline...")` streaming `Completed <node_name>`) | No ETA or per-node elapsed time shown |
| Results dashboard (counts, value, unit, range, flag, explanation) | **Partial** (`marker_rows_for_table` shows Name, Value, Unit, Range, Range source, Flag, Issues; `_render_result_cards` shows explanations) | **Missing** summary counts (`total / normal / high / low` metrics) |
| RAG evidence & source links separate from report data | **Present** (table shows report data/range source; explanation cards have collapsible `Sources` expander with `[S#]` links) | `Sources` are collapsed by default inside `st.expander("Sources")` |
| Safety notices & uncertain-value display | **Present** (`st.warning(DISCLAIMER_TEXT)`, `Issues` column, `unknown` flag cards) | Clean |
| Downloadable summary | **Missing** | No `st.download_button` for JSON/Markdown/text summary |
| Reset / new analysis | **Missing** | No Reset / Clear button to clear `st.session_state` (`report_markers`, `report_result`, `question_result`) |

### 3.3 Documentation Findings (Clean Clone & 23-Item `README.md` Checklist)
Tested `git clone . "$env:TEMP\mediexplain-audit-clone"` and `python --version`:
- **Clean-clone findings:**
  1. `python --version` on `PATH` is `Python 3.14.7`, while `README.md` requires `Python 3.12` and `setup.ps1` calls `python -m venv .venv` (not `py -3.12`).
  2. `README.md` Setup step 1 runs `.\setup.ps1` without instructing the user to start `ollama serve` first (causes `setup.ps1` line 25 to throw if Ollama is stopped).
  3. Committed `setup.ps1` (HEAD `f3e3340`) has the `$ollamaList -notmatch "qwen3:4b"` array bug (fixed in working tree `M setup.ps1`, not yet committed), which triggers `ollama pull` even when models exist and fails behind a TLS proxy (`x509: certificate signed by unknown authority`).
  4. `README.md` does not document `$env:NO_PROXY="127.0.0.1,localhost"` for proxy environments.

**23-Item `README.md` Checklist:**
- **Present (21):** Title/overview, problem statement (implied in overview), features, stack (pinned versions), architecture diagram (Mermaid), RAG workflow (in Features/Architecture), repo structure, prerequisites, Windows 11 install (`setup.ps1`), Ollama install/prereq, model pull/prereq (`qwen3:4b`, `nomic-embed-text`), venv, dependencies (`requirements.txt`), env variables (`.env` / `.env.example`), Langfuse setup, reference-document setup (`data/reference/`), vector DB initialisation (`scripts/build_index.py`), exact launch commands, evaluation commands (`eval/run_eval.py`), safety limitations (`Limitations` + Disclaimer).
- **Missing / Incomplete (3):**
  - **Screenshots:** No embedded UI or Langfuse screenshots (only a link to `docs/langfuse_traces/README.md`).
  - **Troubleshooting:** No dedicated troubleshooting section (e.g., `ollama serve`, `NO_PROXY`, TLS proxy, Python 3.12 `py -3.12`).
  - **Demo video placeholder:** No demo video link or placeholder in `README.md`.

### 3.4 Evaluation Results Check (`eval/results/`)
- **Were `final-2` / `final-3` measured at the old speed?** **Yes.** `eval/results/summary.md` (`final-3`) recorded `latency_seconds` mean `71.0273s` (`TC05`: `360.23s`, `TC02`: `110.95s`) at the documented `5–7 tok/s` speed.
- **Would repeating now change the gate results?** Unlikely to fail the 7 automated gates (`flag_accuracy`, `refusal_correct`, `extraction_accuracy`, `issue_detection`, `citation_valid`, `no_diagnosis`, `grounded_numbers`) because `output_guard` + `fallback_node` replace rejected LLM drafts with deterministic MedlinePlus templates (`used_llm=False, fallback_used=True`). However, **LLM explanation quality** (`used_llm=True` rate and preamble leakage like `HDL` in `tc05`) would degrade unless the `qwen3:4b` preamble/retry issue is fixed.
- **Estimated time to run full 15-case `eval/run_eval.py` at current `4.3 tok/s` CPU speed:**
  - `TC05` measured `750s` (`12.5 min`) vs `360s` in `final-3` (~2.08x slower).
  - Scaling `final-3` total (`15 * 71.03s = 1,065s`) by `1.6x–2.1x` gives **~28–37 minutes** (with `TC11`–`TC13` remaining `<0.1s` each).

---

## 4. Performance Design Options (Analysis Only)

| Option | Design | Expected Seconds Saved (from Measured Numbers) | Risk to Mandatory Requirements | Proving Test |
| --- | --- | --- | --- | --- |
| **A. Progressive Two-Stage Streaming** | Stream `parse_pdf` + deterministic `parse_candidate_lines` + `classify` + `retrieve` snippets immediately; then run Step 1 LLM `extract_markers` (compare/reconcile with parser) and `explain` afterwards. | **Time-to-first-useful-result drops from `~750s` to `<1.0s`** (`parse_pdf=0.358s`, `classify=0.000s`, `retrieve` ~`2–3s`). Total wall time unchanged (`~750s` on CPU). | **Low** if Step 1 LLM still runs and reconciles before final `assemble`; UI must clearly mark initial table as preliminary until Step 1 LLM verification completes. | `tests/test_graph.py` + `AppTest` verifying preliminary table renders `<2s` and final `PipelineResult` matches Step 1 LLM reconciliation. |
| **B. Batched Abnormal Explanation + Lower `num_predict` + Shorter Prompt + Preamble Rejection** | Batch all `high`/`low` markers (`<=4` in `tc05`) into 1 structured/delimited call, reduce `EXPLAIN_NUM_PREDICT` (`300 -> 200`), trim prompt, and reject/strip `"Hmm,"` / `"Okay,"` preambles in `check_output`. | On `tc05`: eliminates 3 initial calls + 4 wasted retry calls (`8` calls / `702s` -> `1` batched call of `~200` tokens = **`~47s`** -> **saves `~655s` (~93% of explain time)**). | **Medium** — single batched call must still preserve per-marker `[S#]` citations and number grounding (`citation_valid=1.0`, `grounded_numbers=1.0`). | `tests/test_retriever.py` + `eval/run_eval.py` on `tc05` checking `used_llm=True`, 0 preamble leaks, and all 7 gates `PASS`. |
| **C. File-Hash Cache + Persistent Chroma + `keep_alive` + Warm-Up** | Confirm Chroma is persistent (already true: `data/chroma/chroma.sqlite3` is loaded, not rebuilt, in `get_retriever`); cache `PipelineResult` by `(sha256(pdf_bytes), age, sex)`; set `keep_alive="30m"` and warm-up at app start. | Repeat identical report: **`~750s -> <0.1s`**. Warm-up eliminates ~`47s` cold-start penalty on first query (`135.85s -> 88.05s` in `run_plain_generation`). | **None** for deterministic/repeat inputs; cache key must include `age`, `sex`, `question`, and prompt/model versions. | Unit test in `tests/test_retriever.py` asserting cache hit skips `ChatOllama.invoke`. |
| **D. Enable Vulkan iGPU (`OLLAMA_IGPU_ENABLE=1`) + Reduce `num_ctx` (`8192 -> 4096`)** | Offload `qwen3:4b` layers to `AMD Radeon(TM) Graphics` via Vulkan and halve KV cache RAM (`num_ctx=4096`, plenty for `~1,162`-token prompts). | Expected **1.5x–3x** token/s speedup if Vulkan iGPU offload succeeds (reduces `~47s` batched explain to `~15–30s`). | **None** (`num_ctx=4096` still >3x max observed prompt `1,162` tokens). | `scripts.smoke_test` + `ollama ps` checking `PROCESSOR` column shows GPU offload. |

**Is 5 seconds achievable?**
- **Yes for Stage 1 (Option A):** Deterministic `parse_pdf` (`0.358s`) + `parse_candidate_lines` + `classify` (`0.000s`) + Chroma `retrieve` (`~2–3s` warm) finishes in **`~2.5–3.5s`**, well under 5 seconds.
- **No for live `qwen3:4b` LLM generation on CPU:** Even a single `100`-token response at `4.3 tok/s` takes **`~23s`** (plus prompt eval), so end-to-end LLM extraction + explanation cannot finish in 5 seconds on CPU without GPU offload or a much smaller/faster model.

---

## 5. Phased Improvement Plan

### Phase 1: Correctness, Thinking-Leakage Fix, `setup.ps1` & `NO_PROXY`
- **Objective:** Stop `qwen3:4b` preamble leakage into user-visible text, eliminate wasted `temperature=0` retries, commit `setup.ps1`, and document `NO_PROXY`.
- **Files to inspect:** `src/rag/retriever.py`, `src/guardrails.py`, `src/prompts.py`, `setup.ps1`, `README.md`.
- **Files to modify:** `src/guardrails.py`, `src/rag/retriever.py`, `setup.ps1`, `README.md`, `tests/test_guardrails.py`.
- **Exact changes:** Add preamble/meta-commentary detection (`"hmm,"`, `"okay, the user"`, `"the user wants"`) to `check_output()`; pass violation feedback into `explain_node` retry or skip identical `temperature=0` retry; commit `setup.ps1` `Out-String` fix; add `NO_PROXY="127.0.0.1,localhost"` note to `README.md`.
- **Acceptance criteria:** `tc05` produces 0 preamble-leaked explanations; 0 identical-prompt wasted retries.
- **Tests & verification:** `pytest -q -m "not ollama"`, `python -m src.rag.retriever report data\samples\tc05_lipid_male35.pdf --age 35 --sex male`.
- **Risks:** Over-strict preamble regex rejecting valid prose (mitigate by anchoring to start of string).

### Phase 2: Performance Optimization
- **Objective:** Cut `tc05` report latency from `~750s` to `<100s` (and `<4s` time-to-first-table).
- **Files to inspect:** `src/config.py`, `src/rag/retriever.py`, `src/prompts.py`, `src/app.py`.
- **Files to modify:** `src/config.py`, `src/rag/retriever.py`, `src/prompts.py`, `src/app.py`.
- **Exact changes:** Implement Option B (batched abnormal explanation call, `num_ctx=4096`), Option C (SHA-256 report cache + `keep_alive="30m"` + app warm-up), and Option A (stream deterministic parser/classify/retrieve results first if approved).
- **Acceptance criteria:** `tc05` explain step runs in 1 LLM call; repeat report `<1s`.
- **Tests & verification:** `tests/test_graph.py`, `tests/test_retriever.py`, 3-run timing script on `tc05`.
- **Risks:** Batched JSON/delimited output parsing failures (mitigate with per-marker fallback).

### Phase 3: UI Redesign (`src/app.py`)
- **Objective:** Close the 3 UI gaps identified in Section 3.2.
- **Files to inspect:** `src/app.py`, `tests/test_app.py`.
- **Files to modify:** `src/app.py`, `tests/test_app.py`.
- **Exact changes:** Add summary metric row (`Total / Normal / High / Low / Unknown`), `st.download_button` (Markdown/JSON summary), `Reset / New Analysis` button clearing `st.session_state`, and fix uploader limit note.
- **Acceptance criteria:** All 8 UI checklist items pass in `AppTest` and live browser inspection; updated screenshots saved to `docs/screenshots/`.
- **Tests & verification:** `pytest -q tests/test_app.py` + Streamlit browser check.
- **Risks:** Streamlit rerun clearing downloaded state (mitigate by storing serialized summary in `st.session_state`).

### Phase 4: README & Onboarding Refresh
- **Objective:** Make clean-clone setup succeed on Windows 11 without hidden prerequisites.
- **Files to inspect:** `README.md`, `setup.ps1`.
- **Files to modify:** `README.md`.
- **Exact changes:** Add Prerequisites note for `py -3.12`, explicit `ollama serve` + `NO_PROXY` + TLS-proxy troubleshooting section, embedded `docs/screenshots/ui_dashboard.png`, and demo video placeholder.
- **Acceptance criteria:** All 23 items in the README checklist are satisfied; clean-clone walkthrough succeeds.
- **Tests & verification:** Clean-clone test + `pytest -q tests/test_repo_hygiene.py` + `python -m scripts.scan_repo`.
- **Risks:** None.

### Phase 5: Re-Evaluation & Refreshed Numbers
- **Objective:** Re-run full 15-case evaluation and update `eval/results/summary.md`, `README.md`, and `docs/FINAL_AUDIT.md`.
- **Files to inspect:** `eval/run_eval.py`, `eval/results/summary.md`, `README.md`, `docs/FINAL_AUDIT.md`.
- **Files to modify:** `eval/results/latest.json`, `eval/results/summary.md`, `README.md`, `docs/FINAL_AUDIT.md`.
- **Exact changes:** Run `.\.venv\Scripts\python.exe -m eval.run_eval --run-name final-4` and update reported metrics/latencies.
- **Acceptance criteria:** All 7 automated gates pass (`1.0000` / `>=0.95`).
- **Tests & verification:** `python -m eval.run_eval --run-name final-4`, `python -m scripts.audit`, `pytest -q`.
- **Risks:** ~30-minute runtime on CPU unless iGPU offload (`OLLAMA_IGPU_ENABLE=1`) is enabled.

---

## 6. Decisions Needed From the User

1. **Option A (Progressive Streaming) display order:** May the UI display deterministic parser + `classify` + MedlinePlus snippets immediately (`<4s`) as a "preliminary" table and update/reconcile it once Step 1 LLM `extract_markers` finishes, or must the UI wait for Step 1 LLM reconciliation before showing any markers?
2. **Normal-marker explanations:** Currently `explain_node` already uses deterministic templates (`_template_for_marker`) for `normal`/`unknown` markers and only calls the LLM for `high`/`low` markers (`MAX_EXPLAIN = 6`). Should we keep this behavior and batch only `high`/`low` markers (Option B)?
3. **Host Ollama GPU offload:** Do you want to test `OLLAMA_IGPU_ENABLE=1` (AMD Radeon iGPU via Vulkan) and `num_ctx=4096`, or keep `100% CPU` as the baseline target?
4. **Pending `setup.ps1` edit:** Should Phase 1 commit the existing `setup.ps1` `Out-String` fix as-is?
5. **Approval to proceed:** Please confirm which options (A/B/C/D) and decisions above you approve before I begin Phase 1 implementation.
