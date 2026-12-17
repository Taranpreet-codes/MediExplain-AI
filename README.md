# MediExplain AI

**Track:** RAG (Guardrailed Two-Step Extraction + RAG)
**Orchestration:** LangGraph two-step pipeline (`qwen3:4b` via local Ollama, `num_ctx=8192`)
**Embeddings:** `nomic-embed-text` via local Ollama, stored in ChromaDB

> **Disclaimer:** MediExplain AI is an educational explainer for CBC and lipid profile PDFs. It does not diagnose conditions, predict outcomes, or recommend medications or treatment.

## Setup (Phase 0)

1. Install [Ollama for Windows](https://ollama.com) and pull the required models:
   ```powershell
   ollama pull qwen3:4b
   ollama pull nomic-embed-text
   ```
2. Create and activate the Python 3.12 virtual environment:
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip check
   ```
3. Run the Phase 0 smoke test:
   ```powershell
   python -m scripts.smoke_test
   ```
