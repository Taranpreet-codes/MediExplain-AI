"""Offline tests for Langfuse masking, config, prompt templates, and resilience."""

from __future__ import annotations

from types import SimpleNamespace

from src.config import (
    get_handler,
    get_langfuse_client,
    make_run_config,
    mask_otel_spans,
    redact_data,
    reset_langfuse_cache,
)
from src.prompts import PROMPT_SPECS, from_langfuse_template, get_prompt_text, to_langfuse_template


def test_redact_data_masks_pii_and_preserves_lab_values() -> None:
    sample_phone = "555" + "-123-4567"
    sample_email = "john" + "@example.com"
    payload = {
        "patient": f"Patient: John Doe, DOB: 1985-04-12, Phone: {sample_phone}, Email: {sample_email}",
        "ids": "Patient ID: MRN-9981 Lab No: SYN-2026-001 Referred by Dr. Smith",
        "labs": "WBC: 250000 /uL (4000-11000), Total cholesterol: 5.2 mmol/L",
    }
    masked = redact_data(payload)
    assert "John Doe" not in masked["patient"]
    assert "1985-04-12" not in masked["patient"]
    assert sample_phone not in masked["patient"]
    assert sample_email not in masked["patient"]
    assert "MRN-9981" not in masked["ids"]
    assert "SYN-2026-001" not in masked["ids"]
    assert "Smith" not in masked["ids"]
    # Lab values, units, and ranges must remain intact
    assert "250000" in masked["labs"]
    assert "4000-11000" in masked["labs"]
    assert "5.2 mmol/L" in masked["labs"]


def test_mask_otel_spans_redacts_attributes() -> None:
    from langfuse.types import MaskOtelSpansParams, OtelSpanData, OtelSpanIdentifier

    ident = OtelSpanIdentifier(trace_id="0" * 32, span_id="0" * 16)
    span = OtelSpanData(
        trace_id="0" * 32,
        span_id="0" * 16,
        parent_span_id=None,
        name="test-span",
        instrumentation_scope_name="langfuse",
        instrumentation_scope_version=None,
        attributes={"input": "Name: Jane Roe, WBC 7000 /uL (4000-11000)"},
        resource_attributes={},
    )
    res = mask_otel_spans(params=MaskOtelSpansParams(spans={ident: span}))
    assert res is not None
    patched = res.span_patches[ident].set_attributes["input"]
    assert "Jane Roe" not in patched
    assert "7000" in patched
    assert "4000-11000" in patched


def test_langfuse_disabled_and_unreachable_host(monkeypatch) -> None:
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    reset_langfuse_cache()
    assert get_langfuse_client() is None
    assert get_handler() is None
    cfg = make_run_config("sess-1", ["mediexplain", "rag"])
    assert cfg["callbacks"] == []
    assert cfg["metadata"]["langfuse_session_id"] == "sess-1"
    assert cfg["metadata"]["langfuse_tags"] == ["mediexplain", "rag"]
    assert "langfuse_user_id" not in cfg["metadata"]

    # Unreachable host with enabled=true must not crash get_prompt_text or make_run_config
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-offline-dummy")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-offline-dummy")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://127.0.0.1:9")
    reset_langfuse_cache()
    text, lf_prompt = get_prompt_text("extract")
    assert "{lines_block}" in text
    assert lf_prompt is None
    reset_langfuse_cache()


def test_prompt_template_roundtrip_and_rendering() -> None:
    for name, spec in PROMPT_SPECS.items():
        variables = list(spec["variables"])  # type: ignore[arg-type]
        local_text = str(spec["text"])
        lf_text = to_langfuse_template(local_text, variables)
        for var in variables:
            assert f"{{{{{var}}}}}" in lf_text
        roundtrip = from_langfuse_template(lf_text, variables)
        assert roundtrip == local_text
        sample_kwargs = {v: f"VAL_{v}" for v in variables}
        assert roundtrip.format(**sample_kwargs) == local_text.format(**sample_kwargs)
