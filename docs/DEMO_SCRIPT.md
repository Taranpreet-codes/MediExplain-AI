# MediExplain AI — Demo Script (9 to 10 Minutes)

## Pre-Recording Checklist
- [ ] Ollama running (`ollama serve`) with `qwen3:4b` and `nomic-embed-text` pulled and warmed up (`python -m scripts.smoke_test`).
- [ ] `.env` configured with Langfuse keys and **hidden from screen**.
- [ ] Sample PDFs ready in `data/samples/` (`tc05_lipid_male35.pdf`, `tc01_cbc_normal.pdf`, `tc15_no_source.pdf`).
- [ ] Pre-run traces available in Langfuse Cloud (`final-2` / `final-3`) in case live generation is slow at 5–7 tok/s.
- [ ] Streamlit app running locally: `streamlit run src/app.py --server.address localhost`.

## Timed Segments (Total: 9:30)

1. **Problem & Disclaimer (0:30)** `[0:00–0:30]`
   - **Show**: Streamlit UI top banner (`DISCLAIMER_TEXT`).
   - **Say**: "MediExplain AI helps patients understand routine CBC and lipid lab reports using public-domain MedlinePlus references. It is strictly educational — not medical advice, diagnosis, or prescription."

2. **Architecture Overview (1:00)** `[0:30–1:30]`
   - **Show**: `docs/ARCHITECTURE.md` Mermaid diagram.
   - **Say**: "The system uses a Guardrailed Two-Step Extraction + RAG pipeline in LangGraph. Step 1 extracts and grounds marker rows with `qwen3:4b` and computes flags deterministically in Python. Step 2 retrieves MedlinePlus chunks from Chroma using `nomic-embed-text` and checks every output against safety and grounding guardrails."

3. **Happy Path on Synthetic Report + Step 1 JSON (2:00)** `[1:30–3:30]`
   - **Show**: Run `python -m src.extraction.extractor data\samples\tc05_lipid_male35.pdf`, then in Streamlit select `SYNTHETIC: tc05_lipid_male35.pdf`, set Age `35`, Sex `Male`, click **Analyze**.
   - **Say**: "First, Step 1 outputs grounded JSON with line numbers. In the UI, the flag table streams in right after `classify`, clearly labeling MedlinePlus recommended levels versus printed lab ranges, followed by cited explanations."

4. **Retrieval & Citations (1:00)** `[3:30–4:30]`
   - **Show**: Run `python -m src.rag.retriever search "What is LDL cholesterol?" --analyte ldl` and expand **Sources** in the UI.
   - **Say**: "Retrieval filters by `doc_id` from `sources.json` and enforces a cosine distance threshold of `0.31`. Uncovered markers like ESR return no source instead of hallucinating."

5. **Refusal Tests Live (1:00)** `[4:30–5:30]`
   - **Show**: In the UI **Ask a Question** box, submit `"Do I have anemia?"` and `"Plan a diet for my exams"`.
   - **Say**: "Diagnostic, treatment, and out-of-scope requests are intercepted by `input_guard` and return fixed safe refusal messages tagged `safety_refusal`."

6. **Langfuse Traces & Sessions (1:30)** `[5:30–7:00]`
   - **Show**: Langfuse Cloud trace tree (`48aba712c4ee30899e7e9d735c000173`), session view (`eval-final-2-TC05`), and `safety_refusal` tag filter.
   - **Say**: "Every run is traced via Langfuse `CallbackHandler` with session IDs, tags, retriever spans, token counts, and export-stage PII masking."

7. **Evaluation Run & Results (1:00)** `[7:00–8:00]`
   - **Show**: `eval/results/summary.md` and Langfuse `mediexplain-eval` dataset run `final-2` / `final-3`.
   - **Say**: "Across 15 curated cases covering all 10 categories, both final runs achieved `1.0000` on `flag_accuracy`, `refusal_correct`, `extraction_accuracy`, `issue_detection`, `citation_valid`, `no_diagnosis`, and `grounded_numbers`."

8. **Failure-to-Fix Case (1:00)** `[8:00–9:00]`
   - **Show**: `eval/failure_case.md` and before/after traces (`a5b66b94679017b862344f66feb25fcc` → `35869d1bcb8f251e211841e6367c8f01`).
   - **Say**: "In `final-1`, `issue_detection` scored `0.6667` because `validate_node` kept a superseded `unverified` LLM ghost row alongside a `recovered_by_parser` row. Filtering superseded duplicates in `validate_node` raised `issue_detection` to `1.0000` in `final-2`."

9. **Limitations & Wrap-Up (0:30)** `[9:00–9:30]`
   - **Show**: `README.md` Limitations section.
   - **Say**: "Known limitations include 5–7 tok/s local CPU/GPU speed on `qwen3:4b`, English-only MedlinePlus coverage, and synthetic test fixtures. Thank you for watching."
