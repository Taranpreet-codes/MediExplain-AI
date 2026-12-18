# Security & Privacy Policy

## Data Handled
- All included reports in `data/samples/` are **synthetic** (`SYNTHETIC SAMPLE` banner, invented IDs `SYN-2026-001`..`015`, no real patient data).
- Uploaded PDFs in Streamlit (`src/app.py`) and CLI (`src/rag/retriever.py`) are processed **strictly in memory** via `UploadStore` (`pdf_ref` UUIDs). Raw PDF bytes are never written to disk by `src/extraction/` and never enter LangGraph `PipelineState`.

## What Is Sent to Langfuse (Masked)
- When `LANGFUSE_ENABLED=true` and keys are set in `.env`, Langfuse receives LangGraph trace spans, retriever documents, and generation metadata.
- `redact_data` and `mask_otel_spans` (`MaskOtelSpansParams` export-stage hook) in `src/config.py` redact `Patient:`, `Name:`, `Referred by`, `Dr.`, `DOB`, dates, phone numbers, emails, `Patient ID`, `MRN`, `UHID`, `Lab No`, and `Sample ID` while preserving lab values, units, and ranges.
- `langfuse_user_id` is never set.

## Secrets Management
- `.env` is ignored by `.gitignore` and never committed. Only `.env.example` (blank keys) is tracked.
- `scripts/scan_repo.py` scans working files and git history for Langfuse keys (`pk-lf-`, `sk-lf-`), `.env` in the index, emails, phone numbers, oversized files (`>5 MB`), and Windows profile paths.

## Using Real Lab Reports
- **Do not** upload real patient reports to a cloud-traced instance unless you accept the privacy risks and compliance requirements.
- To run **100% locally** with zero external network calls, set `LANGFUSE_ENABLED=false` in `.env`.
