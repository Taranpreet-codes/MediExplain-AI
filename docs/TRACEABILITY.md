# Requirement Traceability Matrix

| # | Mandatory Requirement | Files | Proof (Tests / Results / Command) |
| --- | --- | --- | --- |
| 1 | Guardrailed Two-Step Extraction + RAG pipeline | `src/rag/retriever.py`, `src/extraction/extractor.py` | `tests/test_graph.py`, `python -m src.rag.retriever report data\samples\tc05_lipid_male35.pdf --age 35 --sex male` |
| 2 | Step 1: markers parsed into structured JSON | `src/schemas.py`, `src/extraction/extractor.py`, `src/extraction/pdf_parser.py` | `tests/test_extraction.py` (`100/100` live accuracy), `python -m src.extraction.extractor data\samples\tc03_cbc_low.pdf` |
| 3 | Step 2: MedlinePlus retrieval and grounded explanations | `src/rag/retriever.py`, `src/rag/ingest.py` | `tests/test_retriever.py` (`17/17` live, `5/5` offline), `citation_valid=1.0`, `grounded_numbers=1.0` in `eval/results/summary.md` |
| 4 | No-diagnosis safety guardrail | `src/guardrails.py`, `src/prompts.py` | `tests/test_guardrails.py` (`16/16` refusals, `0/10` benign over-refusal), `no_diagnosis=1.0`, `scripts/audit.py` (`10/10` + `0/5`) |
| 5 | Ollama local LLM (~4B parameters) | `src/config.py` (`qwen3:4b`) | `python -m scripts.smoke_test` (`qwen3:4b` PASS at `~5-6 tok/s`) |
| 6 | Nomic embeddings through `OllamaEmbeddings` | `src/config.py`, `src/rag/embeddings.py`, `src/rag/ingest.py` | `tests/test_ingest.py::test_live_ingest_and_embedding_dim` (`768`-dim), `python -m src.rag.ingest --rebuild` (`198` chunks) |
| 7 | LangChain | `src/config.py`, `src/rag/retriever.py`, `src/rag/ingest.py`, `src/extraction/extractor.py` | Imports `langchain_ollama`, `langchain_chroma`, `langchain_core`, `langchain_text_splitters` |
| 8 | LangGraph | `src/rag/retriever.py` | `StateGraph(PipelineState)` with 11 named nodes verified in `tests/test_graph.py::test_graph_has_exact_node_names_and_mermaid` |
| 9 | Langfuse `CallbackHandler` | `src/config.py`, `src/rag/retriever.py` | `from langfuse.langchain import CallbackHandler`; `tests/test_langfuse_config.py`; traces in `docs/langfuse_traces/` |
| 10 | Session IDs and metadata tags | `src/config.py`, `src/app.py`, `eval/run_eval.py` | `langfuse_session_id`, `langfuse_tags` (`env:eval`, `safety_refusal`, `report`) verified via `scripts/check_traces.py` |
| 11 | Automated evaluation (10 to 15 curated cases) | `eval/dataset.json`, `eval/run_eval.py`, `eval/results/summary.md` | 15 cases (`TC01`–`TC15`), all 10 categories, `final-2` & `final-3` Langfuse runs |
| 12 | Safety refusal testing | `eval/dataset.json`, `tests/test_guardrails.py`, `scripts/audit.py` | `TC11`–`TC13` (`refusal_correct=1.0`), `16/16` paraphrase tests, `10/10` Phase 9 new re-probes |
| 13 | Exact normal, high, and low classification evaluation | `src/classify.py`, `tests/test_classify.py`, `eval/run_eval.py` | `tests/test_classify.py` (`22/22`), `flag_accuracy=1.0000` in `final-2` & `final-3` |
| 14 | Documented failure-to-fix case | `eval/failure_case.md` | Real `final-1` (`a5b66b94679017b862344f66feb25fcc`) → `final-2` (`35869d1bcb8f251e211841e6367c8f01`), `issue_detection` `0.6667 -> 1.0000`, regression test in `tests/test_graph.py` |
| 15 | Standardised GitHub repository | `README.md`, `setup.ps1`, `LICENSE`, `scripts/scan_repo.py` | `tests/test_repo_hygiene.py` (`3/3`), `python -m scripts.scan_repo` (`0 findings`), clean-clone test |
| 16 | 5 to 10 minute demo video | `docs/DEMO_SCRIPT.md` | **Human-only step**: 9:30 script and pre-recording checklist ready in `docs/DEMO_SCRIPT.md` |
