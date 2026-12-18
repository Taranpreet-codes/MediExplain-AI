"""Rebuild the persistent Chroma vector index from data/reference/*.md."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rag.ingest import ingest


def main() -> int:
    stats = ingest(rebuild=True)
    print(
        f"Built Chroma index: {stats['total_stored']} chunks in {stats['elapsed_s']:.2f}s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
