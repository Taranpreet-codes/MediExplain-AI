"""Sync MediExplain AI prompts to Langfuse with the 'production' label."""

from __future__ import annotations

import sys

from src.config import flush_langfuse, get_langfuse_client
from src.prompts import PROMPT_SPECS, to_langfuse_template


def main() -> int:
    client = get_langfuse_client()
    if client is None:
        print("Langfuse is disabled or keys are missing; skipping prompt sync.")
        return 1

    for name, spec in PROMPT_SPECS.items():
        variables = list(spec["variables"])  # type: ignore[arg-type]
        template = to_langfuse_template(str(spec["text"]), variables)
        version_tag = str(spec["version"])
        client.create_prompt(
            name=name,
            type="text",
            prompt=template,
            labels=["production"],
            config={"local_version": version_tag},
        )
        print(f"Synced prompt '{name}' (local_version={version_tag}, label=production)")

    flush_langfuse()
    return 0


if __name__ == "__main__":
    sys.exit(main())
