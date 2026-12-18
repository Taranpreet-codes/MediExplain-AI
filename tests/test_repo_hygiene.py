"""Repository hygiene, module docstring, and secret scan tests."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

from scripts.scan_repo import run_scan


def test_repo_scan_is_clean() -> None:
    findings = run_scan()
    assert findings == [], f"Repo scan found issues: {findings}"


def test_gitignore_and_no_env_or_chroma_tracked() -> None:
    gitignore = Path(".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", ".venv", "data/chroma", "__pycache__", ".streamlit/secrets.toml"):
        assert pattern in gitignore

    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    assert ".env" not in tracked
    assert not any("chroma" in ln for ln in tracked)


def test_all_src_modules_have_docstrings() -> None:
    for py_file in Path("src").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        assert ast.get_docstring(tree), f"Missing module docstring in {py_file}"
