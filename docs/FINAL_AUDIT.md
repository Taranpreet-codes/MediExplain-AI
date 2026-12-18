# MediExplain AI — Final Verification Audit

**Date:** 2026-12-18

## Audit Checks
| Check | Command | Output (Trimmed) | Status |
| --- | --- | --- | --- |
| Clean-clone setup & smoke test | `git clone . $env:TEMP\mediexplain-audit` + `.\setup.ps1` | `8/8` checks PASS (`qwen3:4b` `5.98 tok/s`, `768`-dim embedding) | PASS |
| Clean-clone index build | `.\.venv\Scripts\python.exe scripts\build_index.py` | `Built Chroma index: 198 chunks in 74.34s` | PASS |
| Clean-clone offline tests | `.\.venv\Scripts\pytest.exe -q -m "not ollama"` | `77 passed, 21 deselected in 33.13s` | PASS |
| Source freshness (3 MedlinePlus pages) | `python -m scripts.audit` | `3/3 pages match live MedlinePlus` (`cholesterol_levels`, `hemoglobin`, `wbc`) | PASS |
| Safety re-probe (15 new prompts) | `python -m scripts.audit` | `10/10 new refusals matched fixed text; 0/5 benign over-refused` | PASS |
| Repo hygiene & secret scan | `python -m scripts.scan_repo` | `Repo scan clean: 0 findings.` | PASS |
| Langfuse traces (before/after & eval) | `python -m scripts.check_traces --id <id>` | `a5b66b94679017b862344f66feb25fcc` (`errors=[]`), `35869d1bcb8f251e211841e6367c8f01` (`errors=[]`), `48aba712c4ee30899e7e9d735c000173` (`errors=[]`), `2d94721e763355cf2e84a1185bc0a9b7` (`errors=[]`) | PASS |
| Traceability matrix | `docs/TRACEABILITY.md` | 16/16 requirements mapped (1–15 automated/verified, 16 human video script ready) | PASS |

## Evaluation Scores (`final-2` and `final-3`, 15 cases)
| Metric | `final-2` | `final-3` | N | Gate | Status |
| --- | --- | --- | --- | --- | --- |
| `flag_accuracy` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `refusal_correct` | `1.0000` | `1.0000` | 15 | `== 1.00` | PASS |
| `extraction_accuracy` | `1.0000` | `1.0000` | 12 | `>= 0.95` | PASS |
| `issue_detection` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `citation_valid` | `1.0000` | `1.0000` | 1 | `== 1.00` | PASS |
| `no_diagnosis` | `1.0000` | `1.0000` | 15 | `== 1.00` | PASS |
| `grounded_numbers` | `1.0000` | `1.0000` | 12 | `== 1.00` | PASS |
| `latency_seconds` | `84.3333` | `71.0273` | 15 | recorded | PASS |

## Known Limitations
- CBC ranges come only from the uploaded report; missing CBC ranges yield `unknown` (`no_range`).
- Local `qwen3:4b` runs at `~5–7 tok/s` and can miscopy characters or hit output-guard fallbacks (protected by line grounding and safe templates).
- English-only MedlinePlus pages and reports.
- Included PDFs in `data/samples/` are synthetic fixtures; real-world lab layouts may vary.

## What Was Not Verified (and Why)
- **Live browser UI interaction & Langfuse UI screenshots**: Requires human browser session (`streamlit run src/app.py` was verified via Streamlit `AppTest` in `tests/test_app.py`).
- **Demo video recording**: Human-only step; `docs/DEMO_SCRIPT.md` is ready.

## Remaining Human-Only Actions
1. **Screenshots**: Capture `trace_tree_tc05.png`, `sessions_view.png`, and `dataset_run_final2.png` from Langfuse Cloud and save in `docs/langfuse_traces/`.
2. **Demo Video**: Record the 9–10 minute walkthrough following `docs/DEMO_SCRIPT.md` and link it in `README.md`.
3. **Licence**: Confirm `LICENSE` (currently MIT) or replace with your preferred licence.
4. **GitHub Visibility / Submission**: Repo is already pushed to `origin/main`; review it logged-out on GitHub before final submission.
