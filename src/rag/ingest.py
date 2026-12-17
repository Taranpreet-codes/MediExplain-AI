"""Ingest MedlinePlus reference Markdown pages into persistent Chroma."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import time
from collections import Counter
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from src.config import get_embeddings

DEFAULT_REF_DIR = Path("data/reference")
DEFAULT_CHROMA_DIR = Path("data/chroma")
COLLECTION_NAME = "mediexplain_medlineplus"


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


def parse_front_matter(raw_text: str) -> tuple[dict[str, str], str]:
    """Parse simple YAML front matter from a Markdown file."""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw_text, re.DOTALL)
    if not match:
        raise ValueError("Missing YAML front matter")
    meta_block, body = match.group(1), match.group(2)
    meta: dict[str, str] = {}
    for line in meta_block.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        val = val.strip()
        if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
            val = val[1:-1].replace('\\"', '"')
        meta[key.strip()] = val
    return meta, body.strip()


def load_and_chunk_reference_files(ref_dir: Path = DEFAULT_REF_DIR) -> list[Document]:
    """Load Markdown files from ref_dir and split into heading-prefixed 900/120 chunks."""
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "h1"),
            ("##", "h2"),
            ("###", "h3"),
        ],
        strip_headers=True,
    )
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=900,
        chunk_overlap=120,
    )

    chunks: list[Document] = []
    for md_path in sorted(ref_dir.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        url = meta.get("url", "")
        if "/ency/" in url or "/ency/" in body:
            raise ValueError(f"Forbidden /ency/ content detected in {md_path}")

        doc_id = meta["doc_id"]
        title = meta["title"]
        panel = meta["panel"]
        analyte = meta["analyte"]
        retrieved_on = meta["retrieved_on"]
        license_str = meta["license"]

        header_docs = header_splitter.split_text(body)
        idx = 0
        for h_doc in header_docs:
            section = h_doc.metadata.get("h3") or h_doc.metadata.get("h2") or h_doc.metadata.get("h1") or title
            sub_texts = char_splitter.split_text(h_doc.page_content)
            for sub in sub_texts:
                text = sub.strip()
                if not text:
                    continue
                prefixed_content = f"{title} — {section}\n\n{text}"
                digest = hashlib.sha1(f"{doc_id}:{idx}:{prefixed_content}".encode("utf-8")).hexdigest()[:10]
                chunk_id = f"{doc_id}_{idx:03d}_{digest}"
                idx += 1
                chunks.append(
                    Document(
                        page_content=prefixed_content,
                        metadata={
                            "doc_id": doc_id,
                            "chunk_id": chunk_id,
                            "title": title,
                            "url": url,
                            "source": "MedlinePlus, National Library of Medicine",
                            "panel": panel,
                            "analyte": analyte,
                            "section": section,
                            "retrieved_on": retrieved_on,
                            "license": license_str,
                        },
                    )
                )
    return chunks


def ingest(
    ref_dir: Path = DEFAULT_REF_DIR,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    rebuild: bool = False,
    embeddings: Embeddings | None = None,
    batch_size: int = 32,
) -> dict[str, object]:
    """Ingest reference chunks into persistent Chroma and return summary stats."""
    t0 = time.perf_counter()
    if rebuild and chroma_dir.exists():
        shutil.rmtree(chroma_dir)

    chroma_dir.mkdir(parents=True, exist_ok=True)
    docs = load_and_chunk_reference_files(ref_dir)
    embedder = PrefixedEmbeddings(embeddings or get_embeddings())

    vectorstore = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedder,
        persist_directory=str(chroma_dir),
        collection_metadata={"hnsw:space": "cosine"},
    )

    existing = set(vectorstore.get(include=[]).get("ids", []))
    new_docs = [d for d in docs if d.metadata["chunk_id"] not in existing]
    new_ids = [d.metadata["chunk_id"] for d in new_docs]

    for start in range(0, len(new_docs), batch_size):
        batch_docs = new_docs[start : start + batch_size]
        batch_ids = new_ids[start : start + batch_size]
        vectorstore.add_documents(batch_docs, ids=batch_ids)

    elapsed = time.perf_counter() - t0
    counts_by_analyte = dict(sorted(Counter(d.metadata["analyte"] for d in docs).items()))
    total_stored = len(vectorstore.get(include=[]).get("ids", []))

    return {
        "total_chunks": len(docs),
        "new_chunks": len(new_docs),
        "total_stored": total_stored,
        "counts_by_analyte": counts_by_analyte,
        "elapsed_s": round(elapsed, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest MedlinePlus reference pages into Chroma.")
    parser.add_argument("--rebuild", action="store_true", help="Delete and rebuild the Chroma directory.")
    args = parser.parse_args()

    stats = ingest(rebuild=args.rebuild)
    print(
        f"Ingested {stats['new_chunks']} new chunks "
        f"(total_chunks={stats['total_chunks']}, total_stored={stats['total_stored']}) "
        f"in {stats['elapsed_s']:.2f}s"
    )
    for analyte, count in stats["counts_by_analyte"].items():
        print(f"  {analyte}: {count}")


if __name__ == "__main__":
    main()
