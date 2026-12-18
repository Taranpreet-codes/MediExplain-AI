# MediExplain AI — Architecture

MediExplain AI uses a **Guardrailed Two-Step Extraction + RAG** pipeline built with LangChain, LangGraph, Ollama (`qwen3:4b` + `nomic-embed-text`), Chroma, Streamlit, and Langfuse.

## Pipeline Graph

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

## Step 1: Grounded Extraction & Deterministic Classification
1. `parse_pdf` pops PDF bytes from an in-memory `UploadStore` (raw PDF bytes never enter LangGraph state) and extracts numbered lines via `pdfplumber` (rejecting non-PDFs, `>5 MB`, `>5 pages`, and encrypted PDFs).
2. `extract_markers` sends candidate lines to `qwen3:4b` (`method="json_schema"`, `temperature=0`, `reasoning=False`), verifies every extracted field against its cited `line_no`, and recovers missed rows with a deterministic regex parser.
3. `validate` removes superseded `unverified` duplicates when a `recovered_by_parser` row exists on the same `line_no`.
4. `classify` (`src/classify.py`, pure Python) computes `normal`, `high`, `low`, or `unknown` flags deterministically using printed report ranges first (`range_source="report"`) or MedlinePlus lipid levels (`range_source="medlineplus"`).

## Step 2: MedlinePlus RAG & Guardrails
1. `retrieve` queries persistent Chroma (`data/chroma`, cosine distance `<= 0.31`, `k=4`) using `MedlinePlusRetriever(BaseRetriever)` filtered by `doc_id` from `data/sources.json`. Uncovered markers (e.g., ESR) return `[]` without querying Chroma.
2. `explain` runs `qwen3:4b` (`EXPLAIN_NUM_PREDICT=300`) only for `high`/`low` markers (up to `MAX_EXPLAIN=6`); `normal` and `unknown` markers use deterministic templates.
3. `output_guard` checks banned diagnostic phrases, drug/dosing words, `[S#]` citation validity, and number grounding, retrying once and falling back to safe templates if needed.
