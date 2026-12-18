"""Scan tracked/untracked files and git history for secrets, PII, oversized files, and local paths."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

MAX_FILE_BYTES = 5 * 1024 * 1024
_LANGFUSE_KEY_RE = re.compile(r"(?:pk-lf-|sk-lf-)[A-Za-z0-9_-]{8,}")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
_LONG_SECRET_RE = re.compile(r"(?:token|secret|password|api[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9+/=_-]{24,}['\"]?", re.IGNORECASE)

_ALLOWED_EMAIL_DOMAINS = ("noreply@anthropic.com", "example.com")


def _git_lines(args: list[str]) -> list[str]:
    res = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return []
    return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]


def scan_text(text: str, label: str, profile_name: str) -> list[str]:
    """Scan a text blob for secrets, PII, or Windows profile paths."""
    findings: list[str] = []
    if _LANGFUSE_KEY_RE.search(text):
        findings.append(f"{label}: Langfuse key pattern (pk-lf-/sk-lf-)")
    if _LONG_SECRET_RE.search(text):
        findings.append(f"{label}: suspicious long secret/token assignment")
    for m in _EMAIL_RE.finditer(text):
        email = m.group(0).lower()
        if not any(email.endswith(dom) for dom in _ALLOWED_EMAIL_DOMAINS):
            findings.append(f"{label}: email address {email}")
    if _PHONE_RE.search(text):
        findings.append(f"{label}: phone number pattern")
    if profile_name and len(profile_name) >= 2:
        win_path = f"\\Users\\{profile_name}".lower()
        posix_path = f"/Users/{profile_name}".lower()
        low = text.lower()
        if win_path in low or posix_path in low:
            findings.append(f"{label}: Windows/local profile path")
    return findings


def run_scan() -> list[str]:
    """Run all repository hygiene, secret, PII, size, and git-history checks."""
    findings: list[str] = []
    profile_name = os.environ.get("USERNAME") or Path.home().name

    tracked = _git_lines(["ls-files"])
    for rel in tracked:
        if rel == ".env" or rel.endswith("/.env"):
            findings.append(f"Index contains .env: {rel}")
        p = Path(rel)
        if not p.exists() or not p.is_file():
            continue
        if p.stat().st_size > MAX_FILE_BYTES:
            findings.append(f"Tracked file > 5 MB: {rel}")
        if p.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".pyc"}:
            continue
        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
            findings.extend(scan_text(content, rel, profile_name))
        except Exception:
            pass

    for folder in ("data/raw", "data/processed", "data/samples"):
        fp = Path(folder)
        if fp.exists():
            for child in fp.rglob("*"):
                if child.is_file() and child.stat().st_size > MAX_FILE_BYTES:
                    findings.append(f"Data file > 5 MB: {child}")

    # Check full git history for .env or pk-lf-/sk-lf- keys
    hist_env = _git_lines(["log", "--all", "--full-history", "--", ".env"])
    if hist_env:
        findings.append("Git history contains .env")

    hist_diff = subprocess.run(
        ["git", "log", "-p", "--all", "-S", "pk-lf-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if _LANGFUSE_KEY_RE.search(hist_diff.stdout):
        findings.append("Git history contains pk-lf- key")

    hist_diff_sk = subprocess.run(
        ["git", "log", "-p", "--all", "-S", "sk-lf-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if _LANGFUSE_KEY_RE.search(hist_diff_sk.stdout):
        findings.append("Git history contains sk-lf- key")

    return findings


def main() -> int:
    findings = run_scan()
    if findings:
        print("SCAN FAILED:")
        for f in findings:
            print(f"  - {f}")
        return 1
    print("Repo scan clean: 0 findings.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
