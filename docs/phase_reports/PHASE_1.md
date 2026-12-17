# Phase 1 Report: Data, samples, ingestion

## Plan
### Files
- `data/reference/*.md` — 12 fetched MedlinePlus `/lab-tests/` pages with YAML front matter (`doc_id`, `title`, `url`, `panel`, `analyte`, `retrieved_on`, `license`).
- `data/sources.json` — metadata and `covers` mapping for each saved page using canonical marker names (`hemoglobin`, `hematocrit`, `rbc`, `wbc`, `platelets`, `mcv`, `mch`, `mchc`, `rdw`, `total_cholesterol`, `ldl`, `hdl`, `triglycerides`, `non_hdl`, `general`).
- `data/reference_ranges.json` — 13 lipid reference range entries encoded from MedlinePlus with `source_url` and `source_excerpt` verified against saved pages.
- `data/DATASETS.md` — verification record for `joecwales/whiteglove-medical-medlineplus-2025` (Hugging Face) and `saibhossain/rag-practice` (Kaggle).
- `scripts/make_samples.py` — ReportLab generator for synthetic PDFs `tc01`..`tc10`, `tc14`, `tc15` with `SYNTHETIC SAMPLE` banner and `data/samples/manifest.json`.
- `src/rag/__init__.py`, `src/rag/ingest.py` — heading-aware Markdown splitter + 900-char/120-overlap chunker, `search_document:` prefix wrapper around `OllamaEmbeddings`, persistent Chroma store at `data/chroma` with cosine distance, stable chunk IDs, and `--rebuild` flag.
- `pytest.ini` — registers `ollama` marker and sets `pythonpath = .`.
- `tests/test_ingest.py` — offline unit tests (`not ollama`) and live embedding test (`ollama`).

### Approach
1. Answer the Phase 0 `g/dL g/dL` unit question by inspecting `scripts/smoke_test.py`.
2. Fetch live MedlinePlus `/lab-tests/` pages (rejecting `/ency/`), stripping navigation, `<noscript>`, and images while preserving exact fetched text and attribution line.
3. Verify the Hugging Face and Kaggle datasets via API without ingesting unverified/unclear-licence datasets.
4. Encode and verify lipid reference ranges from the saved MedlinePlus pages into `data/reference_ranges.json`.
5. Build `scripts/make_samples.py` to generate all 12 synthetic sample PDFs (including image-only page 2 in `tc09`) and `data/samples/manifest.json`.
6. Implement `src/rag/ingest.py` and `tests/test_ingest.py`, then run all verification commands and check every gate item.

## Risk Review
| Risk | Outcome |
| --- | --- |
| MedlinePlus fetch/layout failure | All 12 `/lab-tests/` pages fetched with HTTP 200; no hard stop needed. |
| Copyrighted `/ency/` text | Checked all saved files and `sources.json`; `Select-String -Pattern "/ency/"` returned nothing. |
| Agent-written medical text | Fetched live HTML and saved extracted text verbatim; URL, word count, and first 200 chars recorded below. |
| Lipid number mismatch | Every rule number in `data/reference_ranges.json` verified against `source_excerpt` and saved pages. |
| Missing `search_document:` prefix | `test_prefixed_embeddings_adds_search_document_prefix` passed. |
| Duplicate chunks or Windows Chroma lock | `--rebuild` deleted/recreated `data/chroma`; second `ingest` run reported `0 new chunks`. |
| Slow CPU embedding | Embedded 198 chunks in 77.81s (under 15 minutes). |
| Dataset login/licence wall | HF dataset carries `license:other`; Kaggle is off-domain PDFs; both recorded in `data/DATASETS.md` and skipped. |
| Sample PDFs vs manifest mismatch | `test_sample_pdfs_match_manifest_and_tc09_page2_blank` passed for all 12 PDFs. |

## Unit Question from Phase 0
In `scripts/smoke_test.py` (line 142), `run_structured_check` formats the detail string as:
`detail=f"{parsed.name}={parsed.value_text} {parsed.unit}"`.
The model returned `value_text="13.8 g/dL"` (including the unit) and `unit="g/dL"`, so the script printed `Hemoglobin=13.8 g/dL g/dL` by appending `{parsed.unit}` after `value_text`. The model did not return `g/dL g/dL` in `unit`. Phase 3 extraction will strip/normalize repeated unit tokens when needed.

## Fetched MedlinePlus Pages
| doc_id | URL | Words | First 200 chars |
| --- | --- | --- | --- |
| `cbc_overview` | https://medlineplus.gov/lab-tests/complete-blood-count-cbc/ | 1053 | `# Complete Blood Count (CBC)  ## What is a Complete Blood Count?  A complete blood count, or CBC, is a group of blood tests that measure the number and size of the different cells in your blood. A CBC` |
| `blood_testing` | https://medlineplus.gov/lab-tests/what-you-need-to-know-about-blood-testing/ | 1291 | `# What You Need to Know About Blood Testing  ## What are blood tests?  Blood tests are used to measure or look at cells, chemicals, proteins, or other substances in your blood. Blood testing, also kno` |
| `hemoglobin` | https://medlineplus.gov/lab-tests/hemoglobin-test/ | 1232 | `# Hemoglobin Test  ## What is a Hemoglobin Test?  A hemoglobin test measures the levels of hemoglobin in your blood. Hemoglobin is an iron-rich protein in your red blood cells. It carries oxygen from ` |
| `hematocrit` | https://medlineplus.gov/lab-tests/hematocrit-test/ | 1453 | `# Hematocrit Test  ## What is a hematocrit test?  A hematocrit test is a blood test that measures the amount (percent) of your blood that is made up of red blood cells. Red blood cells carry oxygen fr` |
| `rbc` | https://medlineplus.gov/lab-tests/red-blood-cell-rbc-count/ | 1254 | `# Red Blood Cell (RBC) Count  ## What is a red blood cell (RBC) count?  A red blood cell (RBC) count measures the number of red blood cells, also known as erythrocytes, in your blood. Red blood cells ` |
| `rbc_indices` | https://medlineplus.gov/lab-tests/red-blood-cell-rbc-indices/ | 1513 | `# Red Blood Cell (RBC) Indices  ## What are red blood cell (RBC) indices?  Red blood cell (RBC) indices measure your red blood cells' size, shape, and quality. Red blood cells are also known as erythr` |
| `mcv` | https://medlineplus.gov/lab-tests/mcv-mean-corpuscular-volume/ | 1193 | `# MCV (Mean Corpuscular Volume)  ## What is an MCV blood test?  MCV stands for mean corpuscular volume. An MCV blood test measures the average size of your red blood cells.  Red blood cells carry oxyg` |
| `rdw` | https://medlineplus.gov/lab-tests/rdw-red-cell-distribution-width/ | 1463 | `# RDW (Red Cell Distribution Width)  ## What is a red cell distribution width test?  A red cell distribution width (RDW) test measures how much the volume and size of your red blood cells (erythrocyte` |
| `wbc` | https://medlineplus.gov/lab-tests/white-blood-count-wbc/ | 1675 | `# White Blood Count (WBC)  ## What is a white blood count (WBC)?  A white blood count measures the number of white blood cells (WBCs) in your blood. White blood cells, also called leukocytes, are part` |
| `platelets` | https://medlineplus.gov/lab-tests/platelet-tests/ | 1994 | `# Platelet Tests  ## What are platelet tests?  Platelets, also known as thrombocytes, are small blood cells. They form in your bone marrow, the sponge-like tissue in your bones. Platelets are essentia` |
| `cholesterol_levels` | https://medlineplus.gov/lab-tests/cholesterol-levels/ | 2208 | `# Cholesterol Levels  ## What is a cholesterol test?  A cholesterol test is a blood test that measures the amount of cholesterol and triglycerides (a type of fat) in your blood. Cholesterol is a waxy,` |
| `triglycerides` | https://medlineplus.gov/lab-tests/triglycerides-test/ | 1701 | `# Triglycerides Test  ## What is a triglycerides test?  A triglycerides test is a blood test that measures the amount of a fat in your blood called triglycerides. High blood triglyceride levels may in` |

All 15 canonical markers (`hemoglobin`, `hematocrit`, `rbc`, `wbc`, `platelets`, `mcv`, `mch`, `mchc`, `rdw`, `total_cholesterol`, `ldl`, `hdl`, `triglycerides`, `non_hdl`, `general`) are covered in `data/sources.json`.

## Verify Output
```text
Generated 12 sample PDFs and manifest.json in data\samples
Ingested 198 new chunks (total_chunks=198, total_stored=198) in 77.81s
  cholesterol: 22
  general: 27
  hematocrit: 17
  hemoglobin: 14
  mcv: 14
  platelets: 21
  rbc: 14
  rbc_indices: 17
  rdw: 16
  triglycerides: 18
  wbc: 18
Ingested 0 new chunks (total_chunks=198, total_stored=198) in 1.03s
  cholesterol: 22
  general: 27
  hematocrit: 17
  hemoglobin: 14
  mcv: 14
  platelets: 21
  rbc: 14
  rbc_indices: 17
  rdw: 16
  triglycerides: 18
  wbc: 18
```
```text
tests/test_ingest.py::test_reference_pages_front_matter_and_no_ency PASSED [ 14%]
tests/test_ingest.py::test_sources_json_covers_and_matches_reference_files PASSED [ 28%]
tests/test_ingest.py::test_reference_ranges_numbers_match_excerpts_and_saved_pages PASSED [ 42%]
tests/test_ingest.py::test_prefixed_embeddings_adds_search_document_prefix PASSED [ 57%]
tests/test_ingest.py::test_chunks_have_metadata_and_no_ency PASSED       [ 71%]
tests/test_ingest.py::test_ingest_idempotent_with_mock_embeddings PASSED [ 85%]
tests/test_ingest.py::test_sample_pdfs_match_manifest_and_tc09_page2_blank PASSED [100%]
======================= 7 passed, 1 deselected in 4.06s =======================

tests/test_ingest.py::test_live_ingest_and_embedding_dim PASSED          [100%]
======================= 1 passed, 7 deselected in 5.69s =======================
```

## Gate Checklist
- [x] Every saved page has complete front matter, a MedlinePlus URL, and no `/ency/` URL; `Select-String -Path data\reference\*.md -Pattern "/ency/"` printed nothing.
- [x] Every canonical marker is covered by at least one page in `data/sources.json`.
- [x] Every number in `data/reference_ranges.json` appears in its `source_excerpt`, and the excerpt appears in the saved page.
- [x] Prefix test passes, and second `ingest` run reports `0 new chunks`.
- [x] Every sample PDF's extracted text matches `data/samples/manifest.json`, and page 2 of `tc09_unreadable.pdf` has no text layer.
- [x] `data/DATASETS.md` states the result for both datasets without invented contents.
- [x] `.env` is not tracked by git, and no secret appears in `git status`.
- [x] This report answers the `g/dL g/dL` question.

## Summary
- **Done**: Fetched 12 MedlinePlus `/lab-tests/` pages, created `data/sources.json`, `data/reference_ranges.json`, `data/DATASETS.md`, `scripts/make_samples.py` (12 synthetic PDFs + `manifest.json`), `src/rag/ingest.py`, `pytest.ini`, and `tests/test_ingest.py`; ingested 198 chunks into `data/chroma`.
- **Evidence**: `make_samples` (12 PDFs), `ingest --rebuild` (198 chunks in 77.81s), second `ingest` (0 new chunks in 1.03s), `pytest -m "not ollama"` (7/7 passed), `pytest -m ollama` (1/1 passed), `Select-String` `/ency/` (empty).
- **Deviations from runbook**: Added `pytest.ini` (`pythonpath = .` and `ollama` marker) in Phase 1 instead of Phase 3 so `pytest` resolves `src` without warnings.
- **Open risks**: None for Phase 1. Note: git commits remain local because the GitHub repo was reported as public.
