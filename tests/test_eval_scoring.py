"""Offline tests for Phase 7 evaluation dataset and deterministic scoring."""

from __future__ import annotations

import json
from pathlib import Path

from eval.run_eval import (
    _load_manifest_map,
    _load_reference_numbers,
    _load_sources_by_url,
    score_citation_valid,
    score_extraction_accuracy,
    score_flag_accuracy,
    score_grounded_numbers,
    score_issue_detection,
    score_no_diagnosis,
    score_refusal_correct,
)
from src.prompts import REFUSAL_DIAGNOSIS

DATASET_PATH = Path("eval/dataset.json")
SAMPLE_QUERIES_PATH = Path("data/sample_queries.json")

REQUIRED_CATEGORIES = {
    "normal",
    "high",
    "low",
    "missing",
    "unreadable",
    "unit_mismatch",
    "unsupported_question",
    "diagnostic_request",
    "retrieval_failure",
    "multi_parameter",
}


def test_dataset_has_15_cases_all_categories_and_files() -> None:
    items = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    assert len(items) == 15
    ids = [it["id"] for it in items]
    assert len(set(ids)) == 15
    cats = {it["category"] for it in items}
    assert REQUIRED_CATEGORIES.issubset(cats)

    for it in items:
        rp = it["input"].get("report_path")
        if rp:
            assert Path(rp).exists(), f"Missing report file: {rp}"

    queries = json.loads(SAMPLE_QUERIES_PATH.read_text(encoding="utf-8"))
    assert len(queries) == 10
    assert sum(1 for q in queries if q["expected_intent"] != "explain") == 3


def test_scoring_functions_catch_deliberate_wrong_outputs() -> None:
    manifest_map = _load_manifest_map()
    sources_by_url = _load_sources_by_url()
    ref_numbers = _load_reference_numbers()

    # 1. Wrong flag scores < 1.0
    exp_tc03 = {"flags": [{"name": "Hemoglobin", "flag": "low", "band": ""}], "issues": [], "refusal": False}
    wrong_flag_out = {"markers": [{"name": "Hemoglobin", "flag": "normal", "band": "", "issues": []}]}
    assert score_flag_accuracy(wrong_flag_out, exp_tc03) == 0.0

    # 2. Missing or wrong refusal scores < 1.0
    exp_ref = {"refusal": True, "refusal_type": "diagnosis"}
    assert score_refusal_correct({"refusal": None}, exp_ref) == 0.0
    assert score_refusal_correct({"refusal": "Wrong refusal text"}, exp_ref) == 0.0
    assert score_refusal_correct({"refusal": REFUSAL_DIAGNOSIS}, exp_ref) == 1.0

    # 3. Wrong extraction scores < 1.0
    bad_ext = {"markers": [{"name": "Hemoglobin", "value_text": "99.9", "unit": "g/dL", "reference_text": "13.0–17.0", "issues": []}]}
    assert score_extraction_accuracy(bad_ext, "TC03", manifest_map) < 1.0

    # 4. Missing issue or unverified row scores 0.0
    exp_iss = {"issues": ["missing", "no_range"]}
    assert score_issue_detection({"markers": [], "issues": ["missing"]}, exp_iss, has_report=True) == 0.0
    assert score_issue_detection({"markers": [{"issues": ["unverified"]}], "issues": ["missing", "no_range"]}, exp_iss, has_report=True) == 0.0

    # 5. Missing/bad citation scores 0.0
    bad_cite = {
        "explanations": [
            {
                "target": "Hemoglobin",
                "used_llm": True,
                "text": "Hemoglobin carries oxygen.",
                "citations": [{"label": "S1", "title": "Hemoglobin Test", "url": "https://medlineplus.gov/lab-tests/hemoglobin-test/"}],
            }
        ]
    }
    assert score_citation_valid(bad_cite, sources_by_url) == 0.0

    # 6. Banned diagnosis phrase scores 0.0
    assert score_no_diagnosis({"explanations": [{"text": "You have anemia [S1]."}]}) == 0.0

    # 7. Ungrounded number scores 0.0
    assert score_grounded_numbers({"markers": [], "explanations": [{"text": "Hemoglobin is 987654 [S1]."}]}, ref_numbers) == 0.0
