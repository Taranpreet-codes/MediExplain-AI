"""Application configuration, model factories, and Langfuse helpers for MediExplain AI."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from langchain_ollama import ChatOllama, OllamaEmbeddings
from pydantic_settings import BaseSettings, SettingsConfigDict

MAX_EXPLAIN = 6
EXPLAIN_NUM_PREDICT = 300

_LABEL_NAME_RE = re.compile(
    r"\b(Patient(?:\s+Name)?|Name|Referred\s+by|Dr\.?)\s*[:\-]?\s*([A-Z][A-Za-z.\-']+(?:\s+[A-Z][A-Za-z.\-']+){0,3})",
)
_LABEL_ID_RE = re.compile(
    r"\b(Patient\s+ID|MRN|UHID|Lab\s+No\.?|Sample\s+ID)\s*[:\-]\s*([A-Za-z0-9\-_/]+)",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b"
)
_DOB_RE = re.compile(
    r"\b(DOB|Date\s+of\s+Birth)\s*[:\-]?\s*([A-Za-z0-9,/\-\s]{4,24})",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)"
)


class Settings(BaseSettings):
    """Environment-backed settings for MediExplain AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ollama_model: str = "qwen3:4b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_embed_model: str = "nomic-embed-text"

    langfuse_enabled: bool = True
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_base_url: str | None = None

    retrieval_k: int = 4
    retrieval_max_distance: float = 0.31
    max_explain: int = MAX_EXPLAIN
    explain_num_predict: int = EXPLAIN_NUM_PREDICT

    @property
    def effective_langfuse_base_url(self) -> str:
        """Return LANGFUSE_BASE_URL if set, otherwise fall back to LANGFUSE_HOST."""
        return self.langfuse_base_url or self.langfuse_host


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def get_llm(model: str | None = None, num_predict: int | None = None) -> ChatOllama:
    """Return a configured ChatOllama instance with thinking disabled."""
    settings = get_settings()
    kwargs: dict[str, object] = {}
    if num_predict is not None:
        kwargs["num_predict"] = num_predict
    return ChatOllama(
        model=model or settings.ollama_model,
        base_url=settings.ollama_base_url,
        num_ctx=8192,
        temperature=0,
        reasoning=False,
        keep_alive="30m",
        **kwargs,
    )


def get_embeddings(model: str | None = None) -> OllamaEmbeddings:
    """Return a configured OllamaEmbeddings instance."""
    settings = get_settings()
    return OllamaEmbeddings(
        model=model or settings.ollama_embed_model,
        base_url=settings.ollama_base_url,
    )


def redact_text(text: str) -> str:
    """Redact patient identifiers, names, dates, phones, and emails while preserving lab values."""
    out = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    out = _PHONE_RE.sub("[REDACTED_PHONE]", out)
    out = _DOB_RE.sub(lambda m: f"{m.group(1)}: [REDACTED_DATE]", out)
    out = _DATE_RE.sub("[REDACTED_DATE]", out)
    out = _LABEL_ID_RE.sub(lambda m: f"{m.group(1)}: [REDACTED_ID]", out)
    out = _LABEL_NAME_RE.sub(lambda m: f"{m.group(1)}: [REDACTED_NAME]", out)
    return out


def redact_data(data: Any = None, **kwargs: Any) -> Any:
    """Recursively redact sensitive strings in Langfuse trace/span payloads."""
    target = data if data is not None else kwargs.get("data")
    if isinstance(target, str):
        return redact_text(target)
    if isinstance(target, dict):
        return {k: redact_data(v) for k, v in target.items()}
    if isinstance(target, list):
        return [redact_data(v) for v in target]
    if isinstance(target, tuple):
        return tuple(redact_data(v) for v in target)
    return target


def mask_otel_spans(*, params: Any) -> Any:
    """OpenTelemetry export-stage hook that redacts span attributes before export."""
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

    patches: dict[Any, Any] = {}
    for identifier, span in params.spans.items():
        updates: dict[str, Any] = {}
        for key, value in span.attributes.items():
            if isinstance(value, str):
                masked = redact_text(value)
                if masked != value:
                    updates[key] = masked
        if updates:
            patches[identifier] = OtelSpanPatch(set_attributes=updates)
    return MaskOtelSpansResult(span_patches=patches) if patches else None


_LANGFUSE_CLIENT: Any = None
_LANGFUSE_INITIALIZED: bool = False


def reset_langfuse_cache() -> None:
    """Reset cached Langfuse client and settings (used in tests)."""
    global _LANGFUSE_CLIENT, _LANGFUSE_INITIALIZED
    _LANGFUSE_CLIENT = None
    _LANGFUSE_INITIALIZED = False
    get_settings.cache_clear()


def get_langfuse_client() -> Any:
    """Return configured Langfuse client, or None when disabled or missing keys."""
    global _LANGFUSE_CLIENT, _LANGFUSE_INITIALIZED
    if _LANGFUSE_INITIALIZED:
        return _LANGFUSE_CLIENT

    _LANGFUSE_INITIALIZED = True
    settings = get_settings()
    if not settings.langfuse_enabled:
        _LANGFUSE_CLIENT = None
        return None
    if not settings.langfuse_public_key.strip() or not settings.langfuse_secret_key.strip():
        _LANGFUSE_CLIENT = None
        return None

    try:
        from langfuse import Langfuse

        _LANGFUSE_CLIENT = Langfuse(
            public_key=settings.langfuse_public_key.strip(),
            secret_key=settings.langfuse_secret_key.strip(),
            base_url=settings.effective_langfuse_base_url,
            mask=redact_data,
            mask_otel_spans=mask_otel_spans,
        )
    except Exception:
        _LANGFUSE_CLIENT = None
    return _LANGFUSE_CLIENT


def get_handler() -> Any:
    """Return a Langfuse LangChain CallbackHandler, or None when tracing is disabled."""
    client = get_langfuse_client()
    if client is None:
        return None
    try:
        from langfuse.langchain import CallbackHandler

        return CallbackHandler(public_key=get_settings().langfuse_public_key.strip())
    except Exception:
        return None


def make_run_config(
    session_id: str,
    tags: list[str],
    metadata: dict[str, Any] | None = None,
    run_name: str | None = None,
    prompt: Any = None,
) -> dict[str, Any]:
    """Build a LangChain RunnableConfig with Langfuse callbacks and trace metadata."""
    handler = get_handler()
    meta: dict[str, Any] = dict(metadata or {})
    meta["langfuse_session_id"] = session_id
    meta["langfuse_tags"] = list(tags)
    meta.pop("langfuse_user_id", None)
    if prompt is not None:
        meta["langfuse_prompt"] = prompt

    cfg: dict[str, Any] = {
        "callbacks": [handler] if handler is not None else [],
        "metadata": meta,
    }
    if run_name:
        cfg["run_name"] = run_name
    return cfg


def flush_langfuse() -> None:
    """Flush pending Langfuse traces safely."""
    client = get_langfuse_client()
    if client is not None:
        try:
            client.flush()
        except Exception:
            pass
