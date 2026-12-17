# Phase 2 Report: Retriever

## Plan
### Files
- `src/rag/embeddings.py` — shared `PrefixedEmbeddings` wrapper (`search_document:` / `search_query:`), imported by both `src/rag/ingest.py` and `src/rag/retriever.py`.
- `src/rag/ingest.py` — imports `PrefixedEmbeddings` from `src/rag/embeddings.py`.
- `src/config.py` — adds `retrieval_k: int = 4` (`RETRIEVAL_K`) and `retrieval_max_distance: float = 0.31` (`RETRIEVAL_MAX_DISTANCE`).
- `src/rag/retriever.py` — `covered(analyte)`, `get_retriever(analyte)`, `retrieve(query, analyte=None, config=None)`, `build_marker_query(marker, flag)`, and `search` CLI subcommand.
- `tests/test_retriever.py` — 5 offline unit tests (`not ollama`) and 17 live retrieval tests (`ollama`).

### Approach
1. Inspected `Chroma.similarity_search_with_score` and `BaseRetriever.invoke` in `.venv`.
2. Extracted `PrefixedEmbeddings` into `src/rag/embeddings.py` and imported it from both `ingest.py` and `retriever.py`.
3. Implemented `MedlinePlusRetriever(BaseRetriever)` filtering by `doc_id` from `data/sources.json` (`covers` + `general`), prefixing queries with `search_query:`, and filtering results by `distance <= max_distance`.
4. Tuned `RETRIEVAL_MAX_DISTANCE` across 13 on-topic and 6 off-topic queries.
5. Verified CLI `search` subcommand, offline tests, live `ollama` tests, and full offline test suite.

## Risk Review
| Risk | Outcome |
| --- | --- |
| Distance vs relevance score confusion | Used `similarity_search_with_score` (cosine distance, lower = closer) and printed raw distances. |
| Threshold fitted to too few queries | Tested 13 on-topic + 6 off-topic queries; gap between groups is `0.1208`. |
| Chroma `$in` filter syntax or empty list | Tested single-doc, multi-doc (`$in`), and no-filter; `covered(analyte)` guards empty `doc_ids`. |
| Missing `search_query:` prefix | `test_prefixed_query_embedding_and_base_retriever_type` asserted `search_query: ` prefix. |
| Uncovered marker (ESR) still gets chunks | `test_uncovered_marker_returns_empty_without_querying_chroma` proved `get_retriever` is not called. |
| Retriever span missing in Langfuse | `MedlinePlusRetriever` subclasses `BaseRetriever`; `RecordingHandler` received `on_retriever_start` and `on_retriever_end`. |

## Threshold Tuning
| Group | Analyte | Query | Best Cosine Distance | Top 2 `doc_id`s |
| --- | --- | --- | --- | --- |
| On-topic | `hemoglobin` | What does a low hemoglobin result mean? | `0.1749` | `hemoglobin`, `hemoglobin` |
| On-topic | `hematocrit` | What is hematocrit and what does a high result mean? | `0.1669` | `hematocrit`, `hematocrit` |
| On-topic | `rbc` | What is red blood cell count and what does a normal result mean? | `0.1682` | `rbc`, `rbc` |
| On-topic | `wbc` | What is WBC and what does a high result mean? | `0.2176` | `wbc`, `wbc` |
| On-topic | `platelets` | What is platelets and what does a low result mean? | `0.1823` | `platelets`, `platelets` |
| On-topic | `mcv` | What is MCV and what does a high result mean? | `0.2356` | `mcv`, `mcv` |
| On-topic | `rdw` | What is RDW and what does a high result mean? | `0.2103` | `rdw`, `rdw` |
| On-topic | `total_cholesterol` | What is total cholesterol and what does a high result mean? | `0.2468` | `cholesterol_levels`, `cholesterol_levels` |
| On-topic | `ldl` | What is LDL cholesterol? | `0.2005` | `cholesterol_levels`, `cholesterol_levels` |
| On-topic | `hdl` | What is HDL cholesterol and what does a low result mean? | `0.1888` | `cholesterol_levels`, `cholesterol_levels` |
| On-topic | `triglycerides` | What is triglycerides and what does a high result mean? | `0.1906` | `triglycerides`, `triglycerides` |
| On-topic | `None` (general) | What is a complete blood count? | `0.1399` | `cbc_overview`, `cbc_overview` |
| On-topic | `None` (general) | What do blood tests measure? | `0.1869` | `blood_testing`, `hemoglobin` |
| Off-topic | `None` | How do I bake bread? | `0.4794` | `rdw` |
| Off-topic | `None` | Who won the football World Cup? | `0.5118` | `cbc_overview` |
| Off-topic | `None` | What is the best medication to treat diabetes? | `0.4092` | `triglycerides` |
| Off-topic | `None` | What is ESR erythrocyte sedimentation rate? | `0.3676` | `rdw` |
| Off-topic | `None` | How do I fix a flat bicycle tire? | `0.4835` | `cholesterol_levels` |
| Off-topic | `None` | What is the capital of France? | `0.5073` | `cbc_overview` |

- **Max on-topic distance**: `0.2468`
- **Min off-topic distance**: `0.3676`
- **Gap**: `0.1208`
- **Chosen `RETRIEVAL_MAX_DISTANCE`**: `0.31` (margin `+0.0632` above max on-topic, `-0.0576` below min off-topic).

## Verify Output
```text
cholesterol_levels_003_30814a51a5 | dist=0.2005 | Cholesterol Levels | Cholesterol Levels — What is it used for?  There is another type of cholesterol called VLDL(very low-density lipoprotein
...
hemoglobin_006_09fb459b09 | dist=0.1749 | Hemoglobin Test | Hemoglobin Test — What do the results mean?  Your results will compare your hemoglobin level to the normal range, which
...
no source
no source
```
```text
tests/test_retriever.py -m "not ollama": 5 passed, 17 deselected in 3.90s
tests/test_retriever.py -m ollama: 17 passed, 5 deselected in 53.03s
pytest -v -m "not ollama": 12 passed, 18 deselected in 4.98s
```

## Gate Checklist
- [x] For every covered marker, a query about it returns a chunk from its own page in the top 2.
- [x] Every off-topic query returns no result.
- [x] An uncovered marker (`esr`) returns an empty list without querying Chroma.
- [x] Mock test proves the `search_query:` prefix is added.
- [x] Distance table and chosen threshold (`0.31`) are in this report with margin `0.1208`.
- [x] Retriever is a LangChain `BaseRetriever` and `retrieve()` passes `config` through.
- [x] Whole test suite so far passes without Ollama (`12 passed`), apart from tests marked `ollama`.

## Summary
- **Done**: Extracted `src/rag/embeddings.py`, added `retrieval_k` and `retrieval_max_distance` to `src/config.py`, implemented `src/rag/retriever.py` (`MedlinePlusRetriever`, `covered`, `get_retriever`, `retrieve`, `build_marker_query`, `search` CLI), tuned threshold to `0.31`, and added `tests/test_retriever.py`.
- **Evidence**: 19-query tuning table (`gap=0.1208`), 4 CLI `search` runs, `test_retriever.py` offline (`5/5`) and `ollama` (`17/17`), full offline suite (`12/12`).
- **Deviations from runbook**: None.
- **Open risks**: None for Phase 2. Git commits remain local because the GitHub repo was reported as public.
