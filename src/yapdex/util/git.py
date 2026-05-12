"""Minimal git interaction (read-only)."""
from __future__ import annotations

import subprocess
from pathlib import Path


def head_commit_hash(repo_path: Path) -> str | None:
    """Return the 40-char SHA of HEAD or None if `repo_path` is not a git repo."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    if len(sha) != 40 or not all(c in "0123456789abcdef" for c in sha):
        return None
    return sha
