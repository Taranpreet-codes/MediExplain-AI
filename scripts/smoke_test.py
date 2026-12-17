"""Phase 0 smoke test: verify Ollama reachability, models, generation, structured JSON, and embeddings."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field

from src.config import get_embeddings, get_llm, get_settings


class SmokeMarker(BaseModel):
    """Small Pydantic schema for Phase 0 structured output smoke test."""

    name: str = Field(description="Lab marker name")
    value_text: str = Field(description="Measured value as text")
    unit: str = Field(description="Measurement unit")


@dataclass
class CheckResult:
    name: str
    passed: bool
    latency_s: float
    prompt_tokens: int | None
    output_tokens: int | None
    tok_per_sec: float | None
    detail: str = ""


def _model_present(available: set[str], target: str) -> bool:
    return target in available or f"{target}:latest" in available


def check_ollama_models(base_url: str, chat_model: str, embed_model: str) -> CheckResult:
    t0 = time.perf_counter()
    try:
        resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=10.0)
        resp.raise_for_status()
        data = resp.json()
        available = {m.get("name", "") for m in data.get("models", [])}
        missing = [m for m in (chat_model, embed_model) if not _model_present(available, m)]
        dt = time.perf_counter() - t0
        if missing:
            return CheckResult(
                name="ollama_reachability_and_models",
                passed=False,
                latency_s=dt,
                prompt_tokens=None,
                output_tokens=None,
                tok_per_sec=None,
                detail=f"Missing model(s): {', '.join(missing)}. Run: ollama pull <model>",
            )
        return CheckResult(
            name="ollama_reachability_and_models",
            passed=True,
            latency_s=dt,
            prompt_tokens=None,
            output_tokens=None,
            tok_per_sec=None,
            detail=f"Found {chat_model} and {embed_model}",
        )
    except Exception as exc:
        dt = time.perf_counter() - t0
        return CheckResult(
            name="ollama_reachability_and_models",
            passed=False,
            latency_s=dt,
            prompt_tokens=None,
            output_tokens=None,
            tok_per_sec=None,
            detail=f"Ollama unreachable at {base_url}: {exc}",
        )


def _extract_tokens(raw_msg: object, wall_s: float) -> tuple[int | None, int | None, float | None]:
    usage = getattr(raw_msg, "usage_metadata", None) or {}
    prompt_tok = usage.get("input_tokens")
    output_tok = usage.get("output_tokens")
    tps = (output_tok / wall_s) if (output_tok is not None and wall_s > 0) else None
    return prompt_tok, output_tok, tps


def run_plain_generation() -> CheckResult:
    llm = get_llm()
    t0 = time.perf_counter()
    try:
        msg = llm.invoke("In one short sentence, what does a hemoglobin blood test measure?")
        dt = time.perf_counter() - t0
        text = (msg.content or "").strip()
        p_tok, o_tok, tps = _extract_tokens(msg, dt)
        passed = len(text) > 0
        return CheckResult(
            name="plain_generation",
            passed=passed,
            latency_s=dt,
            prompt_tokens=p_tok,
            output_tokens=o_tok,
            tok_per_sec=tps,
            detail=f"len={len(text)}",
        )
    except Exception as exc:
        dt = time.perf_counter() - t0
        return CheckResult("plain_generation", False, dt, None, None, None, str(exc))


def run_structured_check(run_idx: int) -> CheckResult:
    llm = get_llm()
    structured = llm.with_structured_output(SmokeMarker, method="json_schema", include_raw=True)
    prompt = (
        "Extract the lab marker from this line as JSON: "
        "'Hemoglobin: 13.8 g/dL (Reference: 13.0 - 17.0)'"
    )
    t0 = time.perf_counter()
    try:
        result = structured.invoke(prompt)
        dt = time.perf_counter() - t0
        raw = result.get("raw")
        parsed = result.get("parsed")
        err = result.get("parsing_error")
        p_tok, o_tok, tps = _extract_tokens(raw, dt)
        if err is not None or not isinstance(parsed, SmokeMarker):
            return CheckResult(
                name=f"structured_json_{run_idx}",
                passed=False,
                latency_s=dt,
                prompt_tokens=p_tok,
                output_tokens=o_tok,
                tok_per_sec=tps,
                detail=f"parsing_error={err!r}, raw_content={getattr(raw, 'content', '')!r}",
            )
        return CheckResult(
            name=f"structured_json_{run_idx}",
            passed=True,
            latency_s=dt,
            prompt_tokens=p_tok,
            output_tokens=o_tok,
            tok_per_sec=tps,
            detail=f"{parsed.name}={parsed.value_text} {parsed.unit}",
        )
    except Exception as exc:
        dt = time.perf_counter() - t0
        return CheckResult(f"structured_json_{run_idx}", False, dt, None, None, None, str(exc))


def run_embedding_check() -> CheckResult:
    embeddings = get_embeddings()
    t0 = time.perf_counter()
    try:
        vec = embeddings.embed_query("search_query: What is a complete blood count?")
        dt = time.perf_counter() - t0
        passed = isinstance(vec, list) and len(vec) > 0 and all(isinstance(x, float) for x in vec)
        return CheckResult(
            name="embedding_query",
            passed=passed,
            latency_s=dt,
            prompt_tokens=None,
            output_tokens=None,
            tok_per_sec=None,
            detail=f"dim={len(vec)}",
        )
    except Exception as exc:
        dt = time.perf_counter() - t0
        return CheckResult("embedding_query", False, dt, None, None, None, str(exc))


def print_table(results: list[CheckResult]) -> None:
    headers = ("Check", "Status", "Latency(s)", "PromptTok", "OutputTok", "Tok/s", "Detail")
    rows = []
    for r in results:
        rows.append(
            (
                r.name,
                "PASS" if r.passed else "FAIL",
                f"{r.latency_s:.2f}",
                str(r.prompt_tokens) if r.prompt_tokens is not None else "-",
                str(r.output_tokens) if r.output_tokens is not None else "-",
                f"{r.tok_per_sec:.2f}" if r.tok_per_sec is not None else "-",
                r.detail,
            )
        )
    widths = [max(len(h), *(len(row[i]) for row in rows)) for i, h in enumerate(headers)]
    fmt = " | ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(fmt.format(*row))


def main() -> int:
    settings = get_settings()
    print(
        f"MediExplain AI Phase 0 Smoke Test | model={settings.ollama_model} "
        f"| embed={settings.ollama_embed_model} | url={settings.ollama_base_url}\n"
    )

    results: list[CheckResult] = []
    reach = check_ollama_models(
        settings.ollama_base_url,
        settings.ollama_model,
        settings.ollama_embed_model,
    )
    results.append(reach)

    if reach.passed:
        results.append(run_plain_generation())
        for i in range(1, 6):
            results.append(run_structured_check(i))
        results.append(run_embedding_check())

    print_table(results)
    all_passed = all(r.passed for r in results) and len(results) == 8
    print(f"\nOverall: {'PASS' if all_passed else 'FAIL'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
