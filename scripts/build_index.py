"""Rebuild the persistent Chroma vector index from data/reference/*.md."""

from __future__ import annotations

import sys

from src.rag.ingest import ingest


def main() -> int:
    stats = ingest(rebuild=True)
    print(
        f"Built Chroma index: {stats['total_stored']} chunks in {stats['elapsed_s']:.2f}s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
