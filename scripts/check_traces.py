"""Verify Langfuse traces by session ID or trace ID."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.config import get_langfuse_client

FORBIDDEN_PATIENT_NAMES = ("Synthetic Case", "John Doe", "Jane Doe")


def fetch_traces_for_session(client: object, session_id: str) -> list[object]:
    """Fetch trace objects for a given session_id from Langfuse API."""
    resp = client.api.trace.list(session_id=session_id, limit=50)  # type: ignore[attr-defined]
    items = getattr(resp, "data", resp) or []
    return [client.api.trace.get(t.id) for t in items]  # type: ignore[attr-defined]


def check_trace(trace: object, *, require_retriever: bool = False) -> list[str]:
    """Return a list of assertion errors for a single Langfuse trace."""
    errors: list[str] = []
    if not getattr(trace, "session_id", None):
        errors.append("Missing session_id on trace")
    tags = getattr(trace, "tags", None) or []
    if not tags:
        errors.append("Missing tags on trace")

    observations = getattr(trace, "observations", None) or []
    obs_types = {str(getattr(o, "type", "")).upper() for o in observations}
    if require_retriever and "RETRIEVER" not in obs_types and not any(
        "retrieve" in str(getattr(o, "name", "")).lower() for o in observations
    ):
        errors.append("Missing retriever observation")

    if not any("GENERATION" in t for t in obs_types) and not observations:
        errors.append("No observations recorded on trace")

    blob = json.dumps(
        {"input": getattr(trace, "input", None), "output": getattr(trace, "output", None)},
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
    parser.add_argument("--export-json", default=None, help="Optional path to export trace JSON.")
    args = parser.parse_args()

    client = get_langfuse_client()
    if client is None:
        print("ERROR: Langfuse client unavailable (missing keys or disabled).")
        return 1

    traces: list[object] = []
    if args.id:
        traces = [client.api.trace.get(args.id)]
    elif args.session:
        traces = fetch_traces_for_session(client, args.session)
    else:
        print("ERROR: Provide --session or --id.")
        return 2

    if not traces:
        print("ERROR: No traces found.")
        return 1

    all_errors: list[str] = []
    for t in traces:
        tid = getattr(t, "id", "unknown")
        errs = check_trace(t)
        print(f"Trace {tid}: session={getattr(t, 'session_id', None)} tags={getattr(t, 'tags', None)} errors={errs}")
        all_errors.extend(errs)

    if args.export_json:
        out = [t.model_dump() if hasattr(t, "model_dump") else str(t) for t in traces]
        Path(args.export_json).write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
