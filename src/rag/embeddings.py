"""Shared embedding wrapper with Nomic task prefixes."""

from __future__ import annotations

from langchain_core.embeddings import Embeddings


class PrefixedEmbeddings(Embeddings):
    """Wrap an Embeddings instance to prepend task prefixes for Nomic embeddings."""

    def __init__(self, base: Embeddings) -> None:
        self._base = base

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks with the 'search_document: ' prefix."""
        prefixed = [
            t if t.startswith("search_document: ") else f"search_document: {t}"
            for t in texts
        ]
        return self._base.embed_documents(prefixed)

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query with the 'search_query: ' prefix."""
        prefixed = text if text.startswith("search_query: ") else f"search_query: {text}"
        return self._base.embed_query(prefixed)
