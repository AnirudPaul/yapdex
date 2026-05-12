"""Parse `git diff --name-status` between two commits into structured entries."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DiffEntry:
    status: str           # one of: A, M, D, R, T (typechange), C (copy)
    path: str             # repo-relative posix path; for renames this is NEW path
    old_path: str | None  # populated only for R/C entries (the source path)


_INTERESTING_STATUS = frozenset({"A", "M", "D", "R", "T", "C"})


def diff_files_between(
    repo: Path,
    base: str,
    head: str,
) -> list[DiffEntry]:
    """Return the list of file changes between commits `base` and `head`.

    Uses `git diff --name-status -M` so renames are reported as `R<score>`.
    Returns [] when no changes (or when base == head).
    Raises subprocess.CalledProcessError if git itself fails.
    """
    if base == head:
        return []
    result = subprocess.run(
        ["git", "diff", "--name-status", "-M", f"{base}..{head}"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    entries: list[DiffEntry] = []
    for raw in result.stdout.splitlines():
        if not raw.strip():
            continue
        parts = raw.split("\t")
        status_raw = parts[0]
        first_char = status_raw[0]
        if first_char not in _INTERESTING_STATUS:
            continue
        if first_char in ("R", "C") and len(parts) >= 3:
            entries.append(DiffEntry(
                status=first_char,
                path=parts[2].replace("\\", "/"),
                old_path=parts[1].replace("\\", "/"),
            ))
        elif len(parts) >= 2:
            entries.append(DiffEntry(
                status=first_char,
                path=parts[1].replace("\\", "/"),
                old_path=None,
            ))
    return entries
