"""Application configuration and model factories for MediExplain AI."""

from functools import lru_cache

from langchain_ollama import ChatOllama, OllamaEmbeddings
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    max_explain: int = 6
    explain_num_predict: int = 300

    @property
    def effective_langfuse_base_url(self) -> str:
        """Return LANGFUSE_BASE_URL if set, otherwise fall back to LANGFUSE_HOST."""
        return self.langfuse_base_url or self.langfuse_host


MAX_EXPLAIN = 6
EXPLAIN_NUM_PREDICT = 300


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
        **kwargs,
    )


def get_embeddings(model: str | None = None) -> OllamaEmbeddings:
    """Return a configured OllamaEmbeddings instance."""
    settings = get_settings()
    return OllamaEmbeddings(
        model=model or settings.ollama_embed_model,
        base_url=settings.ollama_base_url,
    )
