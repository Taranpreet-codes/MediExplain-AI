"""Verify Langfuse traces by session ID or trace ID using Langfuse v2 observations API."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from src.config import get_langfuse_client

FORBIDDEN_PATIENT_NAMES = ("Synthetic Case", "John Doe", "Jane Doe")


def fetch_observations(
    client: Any,
    *,
    session_id: str | None = None,
    trace_id: str | None = None,
) -> dict[str, list[Any]]:
    """Fetch observations from Langfuse v2 API and group them by trace_id."""
    resp = client.api.observations.get_many(
        session_id=session_id,
        trace_id=trace_id,
        fields="core,basic,io,metadata,usage,model",
        limit=100,
    )
    grouped: dict[str, list[Any]] = defaultdict(list)
    for obs in getattr(resp, "data", []) or []:
        grouped[str(obs.trace_id)].append(obs)
    return dict(grouped)


def check_trace_observations(
    trace_id: str,
    observations: list[Any],
    *,
    require_retriever: bool = False,
    require_generation: bool = False,
) -> list[str]:
    """Return a list of assertion errors for a grouped trace's observations."""
    errors: list[str] = []
    if not observations:
        return [f"No observations for trace {trace_id}"]

    session_ids = {getattr(o, "session_id", None) for o in observations if getattr(o, "session_id", None)}
    if not session_ids:
        errors.append("Missing session_id on observations")

    all_tags: set[str] = set()
    for o in observations:
        for t in getattr(o, "tags", None) or []:
            all_tags.add(str(t))
        meta = getattr(o, "metadata", None) or {}
        if isinstance(meta, dict):
            for t in meta.get("tags") or []:
                all_tags.add(str(t))

    if not all_tags:
        errors.append("Missing tags on trace")

    obs_types = {str(getattr(o, "type", "")).upper() for o in observations}
    obs_names = {str(getattr(o, "name", "")).lower() for o in observations}

    if require_retriever and "RETRIEVER" not in obs_types and not any("retrieve" in n for n in obs_names):
        errors.append("Missing retriever observation")

    if require_generation and "GENERATION" not in obs_types:
        errors.append("Missing generation observation")

    if require_generation:
        gens = [o for o in observations if str(getattr(o, "type", "")).upper() == "GENERATION"]
        for g in gens:
            if getattr(g, "latency", None) is None and (
                getattr(g, "end_time", None) is None or getattr(g, "start_time", None) is None
            ):
                errors.append(f"Generation {getattr(g, 'id', '')} missing latency/timestamps")

    blob = json.dumps(
        [{"input": getattr(o, "input", None), "output": getattr(o, "output", None)} for o in observations],
        default=str,
    )
    for forbidden in FORBIDDEN_PATIENT_NAMES:
        if forbidden.lower() in blob.lower():
            errors.append(f"Unmasked label leaked in trace: {forbidden}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Langfuse traces for MediExplain AI.")
    parser.add_argument("--session", default=None, help="Langfuse session_id to inspect.")
    parser.add_argument("--id", default=None, help="Single Langfuse trace ID to inspect.")
    parser.add_argument("--require-retriever", action="store_true", help="Assert a retriever observation exists.")
    parser.add_argument("--require-generation", action="store_true", help="Assert a generation observation exists.")
    parser.add_argument("--export-json", default=None, help="Optional path to export observations JSON.")
    args = parser.parse_args()

    client = get_langfuse_client()
    if client is None:
        print("ERROR: Langfuse client unavailable (missing keys or disabled).")
        return 1

    if not args.session and not args.id:
        print("ERROR: Provide --session or --id.")
        return 2

    grouped = fetch_observations(client, session_id=args.session, trace_id=args.id)
    if not grouped:
        print("ERROR: No observations/traces found.")
        return 1

    all_errors: list[str] = []
    for tid, obs_list in grouped.items():
        errs = check_trace_observations(
            tid,
            obs_list,
            require_retriever=args.require_retriever,
            require_generation=args.require_generation,
        )
        root_tags = set()
        for o in obs_list:
            root_tags.update(getattr(o, "tags", None) or [])
        sess = next((getattr(o, "session_id", None) for o in obs_list if getattr(o, "session_id", None)), None)
        print(f"Trace {tid}: obs={len(obs_list)} session={sess} tags={sorted(root_tags)} errors={errs}")
        all_errors.extend(errs)

    if args.export_json:
        flat = [
            o.model_dump() if hasattr(o, "model_dump") else str(o)
            for obs_list in grouped.values()
            for o in obs_list
        ]
        Path(args.export_json).write_text(json.dumps(flat, indent=2, default=str), encoding="utf-8")

    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
