# Failure-to-Fix Case Study (`final-1` → `final-2`)

## 1. Symptom
During the first full 15-case Langfuse evaluation (`final-1`), `issue_detection` failed the `1.00` gate with a mean score of `0.6667` (`4` failures out of `12` report cases: `TC01`, `TC02`, `TC04`, `TC08`). Specifically, `TC02` (`tc02_cbc_high.pdf`) produced two `WBC` markers — one `unknown` with issue `unverified` and one `high` with issue `recovered_by_parser` — instead of a single grounded `high` marker.

## 2. Expected vs Actual Output (`TC02`)
- **Expected (`TC02`)**: 1 marker (`WBC`, `15200 /µL`, `4000–11000`, `flag: high`, `range_source: report`), `issue_detection = 1.0`.
- **Actual (`final-1`, `TC02`)**: 2 markers on `line_no=5`:
  1. `WBC`, `15200 /µL`, `reference_text: "4000–1100: 15200 /µL (4000–11000"`, `flag: "unknown"`, `issues: ["unverified"]`
  2. `WBC`, `15200 /µL`, `reference_text: "4000–11000"`, `flag: "high"`, `issues: ["recovered_by_parser"]`
  - `issue_detection = 0.0` (because `"unverified"` appeared on a correct report row).

## 3. Before Trace ID
- **Run**: `final-1`
- **Trace ID (`TC02`)**: `a5b66b94679017b862344f66feb25fcc`
- **Langfuse**: `https://cloud.langfuse.com/trace/a5b66b94679017b862344f66feb25fcc` (session `eval-final-1-TC02`)
- Also observed on `TC01` (`21488b87b32e74e93310cf9fe76f56f7`), `TC04` (`256ca351ff3dc9ead721c8b126795088`), `TC08` (`b00535c20bb122f82edfc69a88ba0037`).

## 4. Root Cause (from the Trace)
Inspecting the `ChatOllama` and `extract_markers` observations in trace `a5b66b94679017b862344f66feb25fcc` showed:
1. Step 1 `qwen3:4b` structured output miscopied the `reference_text` string on `line_no=5` (`"4000–1100: 15200 /µL (4000–11000"`).
2. The grounding check in `src/extraction/extractor.py` rejected that row and tagged it `unverified`, and the deterministic parser recovered the exact row on `line_no=5` with `recovered_by_parser`.
3. `validate_node` in `src/rag/retriever.py` forwarded **both** the superseded `unverified` LLM ghost row and the `recovered_by_parser` row into `classify` and `PipelineResult.markers`, causing `TC02` to emit a spurious `unknown/unverified` marker alongside the recovered `high` marker.
4. Additionally, in `explain` observations of `a5b66b94679017b862344f66feb25fcc`, `qwen3:4b` spent its `300`-token budget on chain-of-thought preamble (`"Okay, the user wants me to act as..."`) before reaching `[S1]`, causing `output_guard` to route to `fallback`.

## 5. The Change
- **Files modified**:
  - `src/rag/retriever.py` (`validate_node`): filter out any `unverified` marker whose `line_no` already has a `recovered_by_parser` marker, while keeping `unverified` when no recovery exists.
  - `src/prompts.py` (`EXPLAIN_PROMPT`, synced to Langfuse `production`): tightened instruction to start immediately with the explanation text with no preamble or self-talk.
  - `tests/test_graph.py`: added regression test `test_validate_drops_superseded_unverified_when_recovered`.

## 6. Scores Before and After
| Metric | Before (`final-1`) | After (`final-2`) |
| --- | --- | --- |
| `flag_accuracy` | `1.0000` (`n=12`) | `1.0000` (`n=12`) |
| `refusal_correct` | `1.0000` (`n=15`) | `1.0000` (`n=15`) |
| `extraction_accuracy` | `1.0000` (`n=12`) | `1.0000` (`n=12`) |
| `issue_detection` | **`0.6667`** (`n=12`, FAIL) | **`1.0000`** (`n=12`, PASS) |
| `citation_valid` | `None` (`n=0`) | `1.0000` (`n=1`, PASS) |
| `no_diagnosis` | `1.0000` (`n=15`) | `1.0000` (`n=15`) |
| `grounded_numbers` | `1.0000` (`n=12`) | `1.0000` (`n=12`) |

## 7. After Trace ID & Regression Test
- **Run**: `final-2`
- **Trace ID (`TC02`)**: `35869d1bcb8f251e211841e6367c8f01` (`issue_detection = 1.0`)
- **Langfuse**: `https://cloud.langfuse.com/trace/35869d1bcb8f251e211841e6367c8f01`
- **Regression test**: `tests/test_graph.py::test_validate_drops_superseded_unverified_when_recovered` (passes offline).
