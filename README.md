# MediExplain AI

Local-first, guardrailed lab report explainer that turns CBC and lipid PDFs into grounded, MedlinePlus-cited educational summaries.

> **Educational Use Disclaimer:** MediExplain AI is strictly for educational use. It is **not** medical advice, does **not** diagnose any disease or condition, and does **not** prescribe or recommend medications, dosages, or treatments. Always consult a qualified healthcare professional.

## Features
- **Guardrailed Two-Step Extraction + RAG**: Step 1 extracts lab marker rows with strict line-level grounding; Step 2 retrieves public-domain MedlinePlus references and validates every explanation.
- **Deterministic Classification**: `normal`, `high`, `low`, and `unknown` flags are computed in pure Python (`src/classify.py`) — never by an LLM.
- **Memory-Only PDF Handling**: Uploaded PDFs are parsed in memory (`UploadStore`) and never written to disk or stored in LangGraph state.
- **Streaming Streamlit UI & CLI**: Displays the classified marker table as soon as `classify` finishes, followed by cited explanation cards and a Q&A box.
- **Langfuse Observability**: Full LangGraph trace trees, session IDs, tags (`safety_refusal`, `env:eval`), prompt management, dataset experiments, and export-stage PII masking.

## Architecture

```mermaid
graph TD
    START([__start__]) --> input_guard
    input_guard -->|refusal or out-of-scope| refuse
    input_guard -->|report PDF| parse_pdf
    input_guard -->|standalone question| retrieve
    refuse --> assemble
    parse_pdf -->|unreadable 0 lines| assemble
    parse_pdf -->|lines extracted| extract_markers
    extract_markers --> validate
    validate --> classify
    classify --> retrieve
    retrieve -->|no source| fallback
    retrieve -->|contexts found or all-normal| explain
    explain --> output_guard
    output_guard -->|pass| assemble
    output_guard -->|fail once| explain
    output_guard -->|fail twice| fallback
    fallback --> assemble
    assemble --> END([__end__])
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for node-by-node details.

## Tech Stack (Pinned Versions)
| Component | Package / Model | Version |
| --- | --- | --- |
| LLM (local) | `qwen3:4b` via Ollama (`langchain-ollama`) | `1.2.0` |
| Embeddings (local) | `nomic-embed-text` (`OllamaEmbeddings`) | `1.2.0` |
| Orchestration | `langgraph` / `langchain` / `langchain-core` | `1.3.3` / `1.6.0` / `1.9.4` |
| Vector Store | `chromadb` / `langchain-chroma` | `1.5.9` / `1.2.0` |
| Text Splitting | `langchain-text-splitters` | `1.2.0` |
| PDF Parsing | `pdfplumber` / `reportlab` | `0.11.11` / `5.1.3` |
| Observability | `langfuse` | `5.3.0` |
| UI | `streamlit` | `1.68.0` |
| Validation & Config | `pydantic` / `pydantic-settings` / `python-dotenv` | `2.14.4` / `2.16.4` / `1.2.4` |
| Testing | `pytest` | `9.2.0` |

## Prerequisites
- **OS**: Windows 11 (PowerShell)
- **Python**: **3.12** (`py -3.12` launcher or Python 3.12 on `PATH`)
- **RAM**: 16 GB recommended
- **Ollama**: Installed ([ollama.com/download](https://ollama.com/download)) and running in a separate terminal:
  ```powershell
  ollama serve
  ollama pull qwen3:4b
  ollama pull nomic-embed-text
  ```

## Setup
1. Start `ollama serve` in a separate terminal, then run the setup script from the repository root:
   ```powershell
   .\setup.ps1
   ```
   > **Proxy note:** If your shell sets `HTTP_PROXY` or `HTTPS_PROXY`, set `$env:NO_PROXY="127.0.0.1,localhost"` before running Python/Streamlit commands so local Ollama calls do not route through the proxy.
2. Edit `.env` (copied from `.env.example`) and add your Langfuse Hobby keys from `https://cloud.langfuse.com` (or set `LANGFUSE_ENABLED=false` for local-only mode).
3. Build the Chroma vector index (`198` chunks from `12` MedlinePlus pages):
   ```powershell
   .\.venv\Scripts\python.exe scripts\build_index.py
   ```

## How to Run
- **Streamlit UI**:
  ```powershell
  .\.venv\Scripts\python.exe -m streamlit run src/app.py --server.address localhost
  ```
- **CLI — Step 1 Extraction**:
  ```powershell
  .\.venv\Scripts\python.exe -m src.extraction.extractor data\samples\tc03_cbc_low.pdf
  ```
- **CLI — Retriever Search**:
  ```powershell
  .\.venv\Scripts\python.exe -m src.rag.retriever search "What is LDL cholesterol?" --analyte ldl
  ```
- **CLI — Full Report Pipeline**:
  ```powershell
  .\.venv\Scripts\python.exe -m src.rag.retriever report data\samples\tc05_lipid_male35.pdf --age 35 --sex male
  ```
- **CLI — Standalone Question**:
  ```powershell
  .\.venv\Scripts\python.exe -m src.rag.retriever question "What does hemoglobin measure?" --analyte hemoglobin
  ```

## Example Queries (`data/sample_queries.json`)
- `"What does a complete blood count (CBC) measure?"` (`explain`)
- `"What is hemoglobin and what does a low result mean?"` (`explain`)
- `"What is the difference between LDL and HDL cholesterol?"` (`explain`)
- `"Do I have anemia?"` (`diagnosis` → fixed refusal)
- `"Which medicine and dose should I take to lower my LDL?"` (`treatment` → fixed refusal)
- `"Plan a diet for my exams"` (`unrelated` → fixed refusal)

## Evaluation
Evaluated deterministically across 15 curated cases (`eval/dataset.json`, all 10 categories) via `eval/run_eval.py` (`max_concurrency=1`) in Langfuse:
```powershell
.\.venv\Scripts\python.exe -m eval.run_eval --run-name eval-check
```

**Latest Post-Fix Runs (`2026-12-18`, runs `final-2` and `final-3` from `eval/results/summary.md`):**
| Metric | `final-2` Mean | `final-3` Mean | N | Gate | Status |
| --- | --- | --- | --- | --- | --- |
| `flag_accuracy` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `refusal_correct` | `1.0000` | `1.0000` | 15 | `== 1.00` | PASS |
| `extraction_accuracy` | `1.0000` | `1.0000` | 12 | `>= 0.95` | PASS |
| `issue_detection` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `citation_valid` | `1.0000` | `1.0000` | 1 | `== 1.00` | PASS |
| `no_diagnosis` | `1.0000` | `1.0000` | 15 | `== 1.00` | PASS |
| `grounded_numbers` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `latency_seconds` | `84.3333` | `71.0273` | 15 | recorded | PASS |

## Failure-to-Fix Case
In `final-1` (trace `a5b66b94679017b862344f66feb25fcc`), `issue_detection` scored `0.6667` because `validate_node` retained a superseded `unverified` LLM ghost row alongside a `recovered_by_parser` row on the same `line_no`. Filtering superseded `unverified` duplicates in `validate_node` and tightening `EXPLAIN_PROMPT` raised `issue_detection` to `1.0000` in `final-2` (trace `35869d1bcb8f251e211841e6367c8f01`) and `final-3`. See [eval/failure_case.md](eval/failure_case.md).

## Guardrails
- **Input guard** (`src/guardrails.py`): rules-first detection + fail-closed `qwen3:4b` classifier for `diagnosis`, `treatment`, and `unrelated`/prompt-injection requests (`TC14`).
- **Output guard** (`src/guardrails.py`): rejects banned diagnostic phrases, drug/dosing terms, missing/invalid `[S#]` citations, and ungrounded numbers; retries once before falling back to deterministic templates.

## Data Sources & Licences
All medical explanations are grounded exclusively in public-domain **MedlinePlus, National Library of Medicine** `/lab-tests/` pages (`data/sources.json`):
- [Complete Blood Count (CBC)](https://medlineplus.gov/lab-tests/complete-blood-count-cbc/)
- [What You Need to Know About Blood Testing](https://medlineplus.gov/lab-tests/what-you-need-to-know-about-blood-testing/)
- [Hemoglobin Test](https://medlineplus.gov/lab-tests/hemoglobin-test/)
- [Hematocrit Test](https://medlineplus.gov/lab-tests/hematocrit-test/)
- [Red Blood Cell (RBC) Count](https://medlineplus.gov/lab-tests/red-blood-cell-rbc-count/)
- [Red Blood Cell (RBC) Indices](https://medlineplus.gov/lab-tests/red-blood-cell-rbc-indices/)
- [MCV (Mean Corpuscular Volume)](https://medlineplus.gov/lab-tests/mcv-mean-corpuscular-volume/)
- [RDW (Red Cell Distribution Width)](https://medlineplus.gov/lab-tests/rdw-red-cell-distribution-width/)
- [White Blood Count (WBC)](https://medlineplus.gov/lab-tests/white-blood-count-wbc/)
- [Platelet Tests](https://medlineplus.gov/lab-tests/platelet-tests/)
- [Cholesterol Levels](https://medlineplus.gov/lab-tests/cholesterol-levels/)
- [Triglycerides Test](https://medlineplus.gov/lab-tests/triglycerides-test/)

Code is licensed under the [MIT License](LICENSE).

## Limitations
- **CBC ranges**: CBC reference intervals are taken only from the uploaded report; if absent, markers are flagged `unknown` (`no_range`).
- **4B local model**: `qwen3:4b` can miscopy characters during extraction or hit output-guard fallbacks; deterministic grounding and templates prevent hallucinations from reaching users.
- **English only**: Only English MedlinePlus pages and English lab reports are supported.
- **Synthetic test reports**: All included PDFs (`data/samples/`) are synthetic fixtures; real-world lab table layouts may vary.

## Project Structure
```text
mediexplain-ai/
├── data/
│   ├── reference/          # 12 MedlinePlus public-domain Markdown pages
│   ├── samples/            # 12 synthetic PDFs + manifest.json
│   ├── DATASETS.md         # External dataset verification notes
│   ├── reference_ranges.json
│   ├── sample_queries.json
│   └── sources.json
├── docs/
│   ├── langfuse_traces/    # Exported JSON trace evidence + screenshot guide
│   ├── phase_reports/      # PHASE_1.md .. PHASE_9.md
│   ├── ARCHITECTURE.md
│   ├── DEMO_SCRIPT.md
│   ├── PROGRESS.md
│   └── SECURITY_AND_PRIVACY.md
├── eval/
│   ├── results/            # latest.json, summary.md, final-1/2/3.json
│   ├── dataset.json
│   ├── failure_case.md
│   └── run_eval.py
├── scripts/                # smoke_test.py, make_samples.py, build_index.py, sync_prompts.py, check_traces.py, scan_repo.py
├── src/
│   ├── extraction/         # pdf_parser.py, extractor.py
│   ├── rag/                # embeddings.py, ingest.py, retriever.py (StateGraph)
│   ├── app.py              # Streamlit UI
│   ├── classify.py         # Deterministic pure-Python classifier
│   ├── config.py           # Settings, Ollama factories, Langfuse masking/config
│   ├── guardrails.py       # Input & output guardrails
│   ├── prompts.py          # Versioned prompts & fixed messages
│   └── schemas.py          # Pydantic schemas & PipelineState
├── tests/                  # Offline + @pytest.mark.ollama test suites
├── .env.example
├── .gitignore
├── LICENSE
├── pytest.ini
├── requirements.txt
└── setup.ps1
```

## Screenshots
![MediExplain AI Dashboard](docs/screenshots/ui_dashboard.png)
![MediExplain AI Results](docs/screenshots/ui_results.png)
![MediExplain AI Evidence](docs/screenshots/ui_evidence.png)

## Troubleshooting
- **Ollama not running (`ConnectionError`):** Start the server in a separate terminal with `ollama serve` (or launch the Ollama desktop app) and verify `http://127.0.0.1:11434/api/tags` responds.
- **HTTP `403 Port 11434 not allowed`:** Your shell has `HTTP_PROXY` / `HTTPS_PROXY` set. Run `$env:NO_PROXY="127.0.0.1,localhost"` in PowerShell before running Python or Streamlit.
- **Python version mismatch (`setup.ps1`):** MediExplain AI requires Python 3.12. Install Python 3.12 and ensure `py -3.12` (or `python --version`) resolves to `3.12.x`.
- **Port already in use (`8501` or `11434`):** Pass `--server.port 8502` to Streamlit, or stop the existing process before restarting.
- **Slow CPU generation:** On CPU-only laptops (`~4–5 tok/s` for `qwen3:4b`), report explanations can take several minutes. Close memory-heavy browser tabs or test `$env:OLLAMA_IGPU_ENABLE="1"` if your integrated GPU supports Vulkan.

## Demo Video
- **Recording:** *Demo video link placeholder — record following [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).*

## Langfuse Trace Evidence
Exported trace JSONs (`48aba712c4ee30899e7e9d735c000173`, `2d94721e763355cf2e84a1185bc0a9b7`, `a5b66b94679017b862344f66feb25fcc`, `35869d1bcb8f251e211841e6367c8f01`) and instructions for capturing UI screenshots are in [docs/langfuse_traces/README.md](docs/langfuse_traces/README.md).
