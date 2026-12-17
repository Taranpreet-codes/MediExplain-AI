"""LangChain BaseRetriever and CLI for MedlinePlus Chroma retrieval."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from langchain_chroma import Chroma
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.config import get_embeddings, get_settings
from src.rag.embeddings import PrefixedEmbeddings
from src.rag.ingest import COLLECTION_NAME, DEFAULT_CHROMA_DIR

DEFAULT_SOURCES_PATH = Path("data/sources.json")


def _load_sources(sources_path: Path = DEFAULT_SOURCES_PATH) -> list[dict[str, Any]]:
    return json.loads(sources_path.read_text(encoding="utf-8"))


def covered(analyte: str | None, sources_path: Path = DEFAULT_SOURCES_PATH) -> bool:
    """Return True if analyte is None or covered by at least one page in sources.json."""
    if analyte is None:
        return True
    key = analyte.strip().lower()
    if not key:
        return True
    for entry in _load_sources(sources_path):
        if key in [c.lower() for c in entry.get("covers", [])]:
            return True
    return False


def doc_ids_for_analyte(analyte: str | None, sources_path: Path = DEFAULT_SOURCES_PATH) -> list[str]:
    """Return doc_ids whose covers list includes analyte or 'general'."""
    if analyte is None:
        return []
    key = analyte.strip().lower()
    doc_ids: list[str] = []
    for entry in _load_sources(sources_path):
        covers = [c.lower() for c in entry.get("covers", [])]
        if key in covers or "general" in covers:
            doc_ids.append(entry["doc_id"])
    return doc_ids


class MedlinePlusRetriever(BaseRetriever):
    """LangChain BaseRetriever over Chroma with cosine distance thresholding."""

    vectorstore: Any = Field(description="Chroma vectorstore instance")
    k: int = Field(default=4)
    max_distance: float = Field(default=0.60)
    chroma_filter: dict[str, Any] | None = Field(default=None)

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        pairs = self.vectorstore.similarity_search_with_score(
            query,
            k=self.k,
            filter=self.chroma_filter,
        )
        kept: list[Document] = []
        for doc, dist in pairs:
            score = float(dist)
            if score <= self.max_distance:
                doc.metadata["distance"] = round(score, 4)
                kept.append(doc)
        return kept


def get_retriever(
    analyte: str | None = None,
    *,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    sources_path: Path = DEFAULT_SOURCES_PATH,
    embeddings: Embeddings | None = None,
    k: int | None = None,
    max_distance: float | None = None,
) -> BaseRetriever:
    """Build a LangChain BaseRetriever filtered by analyte doc_ids."""
    settings = get_settings()
    embedder = PrefixedEmbeddings(embeddings or get_embeddings())
    vectorstore = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedder,
        persist_directory=str(chroma_dir),
        collection_metadata={"hnsw:space": "cosine"},
    )
    chroma_filter: dict[str, Any] | None = None
    if analyte is not None:
        ids = doc_ids_for_analyte(analyte, sources_path=sources_path)
        if len(ids) == 1:
            chroma_filter = {"doc_id": ids[0]}
        elif len(ids) > 1:
            chroma_filter = {"doc_id": {"$in": ids}}
        else:
            chroma_filter = {"doc_id": "__none__"}

    return MedlinePlusRetriever(
        vectorstore=vectorstore,
        k=k if k is not None else settings.retrieval_k,
        max_distance=max_distance if max_distance is not None else settings.retrieval_max_distance,
        chroma_filter=chroma_filter,
    )


def retrieve(
    query: str,
    analyte: str | None = None,
    config: RunnableConfig | None = None,
    *,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    sources_path: Path = DEFAULT_SOURCES_PATH,
    embeddings: Embeddings | None = None,
    k: int | None = None,
    max_distance: float | None = None,
) -> list[Document]:
    """Single retrieval entry point; returns [] for uncovered analytes without querying Chroma."""
    if analyte is not None and not covered(analyte, sources_path=sources_path):
        return []
    retriever = get_retriever(
        analyte=analyte,
        chroma_dir=chroma_dir,
        sources_path=sources_path,
        embeddings=embeddings,
        k=k,
        max_distance=max_distance,
    )
    return retriever.invoke(query, config=config)


def build_marker_query(marker: str, flag: str) -> str:
    """Build a canonical retrieval query for a marker and explicit flag (high/low/normal)."""
    clean_flag = flag.strip().lower()
    if clean_flag not in {"high", "low", "normal"}:
        raise ValueError(f"Unsupported flag for query: {flag!r}")
    return f"What is {marker} and what does a {clean_flag} result mean?"


def _cmd_search(args: argparse.Namespace) -> int:
    docs = retrieve(args.query, analyte=args.analyte)
    if not docs:
        print("no source")
        return 0
    for doc in docs:
        chunk_id = doc.metadata.get("chunk_id", "-")
        dist = doc.metadata.get("distance", "-")
        title = doc.metadata.get("title", "-")
        snippet = doc.page_content.replace("\n", " ")[:120]
        print(f"{chunk_id} | dist={dist} | {title} | {snippet}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(description="MediExplain AI RAG retriever CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_p = subparsers.add_parser("search", help="Search MedlinePlus chunks in Chroma.")
    search_p.add_argument("query", help="Search query text.")
    search_p.add_argument("--analyte", default=None, help="Canonical analyte name to filter by.")
    search_p.set_defaults(func=_cmd_search)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
