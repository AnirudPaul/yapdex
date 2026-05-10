"""Detect when the on-disk index is too divergent from HEAD to update incrementally."""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

from repolens.util.hashing import content_hash


def _commit_distance(repo: Path, base: str, head: str) -> int | None:
    """Number of commits in `base..head` (or None if not reachable)."""
    try:
        result = subprocess.run(
            ["git", "rev-list", "--count", f"{base}..{head}"],
            cwd=repo, check=True, capture_output=True, text=True,
        )
        return int(result.stdout.strip())
    except (subprocess.CalledProcessError, ValueError):
        return None


def _commit_exists(repo: Path, sha: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", sha],
        cwd=repo, check=False, capture_output=True,
    )
    return result.returncode == 0


def _sampled_content_hash_mismatch(
    conn: sqlite3.Connection,
    repo_root: Path,
    sample_size: int,
) -> bool:
    """Return True when sampled indexed symbols no longer match the working tree.

    Heuristic: pick a few indexed symbols at random; for each, slice the symbol's
    byte range out of the current file on disk and recompute its content_hash.
    If a clear majority diverge from the stored hash, the index is drifted from
    the working tree and a full rebuild is the safe choice.
    """
    rows = conn.execute(
        """
        SELECT f.path AS path,
               s.content_hash AS stored_hash,
               s.byte_start AS byte_start,
               s.byte_end AS byte_end
        FROM files f
        JOIN symbols s ON s.file_id = f.id
        ORDER BY RANDOM() LIMIT ?
        """,
        (sample_size,),
    ).fetchall()
    if not rows:
        return False
    mismatches = 0
    for r in rows:
        abs_path = repo_root / r["path"]
        if not abs_path.exists():
            # File deleted outright — unambiguous drift; short-circuit.
            return True
        try:
            file_bytes = abs_path.read_bytes()
        except OSError:
            mismatches += 1
            continue
        if r["byte_end"] > len(file_bytes):
            # Stored byte range extends past the current file — unambiguous drift.
            return True
        slice_bytes = file_bytes[r["byte_start"]: r["byte_end"]]
        slice_text = slice_bytes.decode("utf-8", errors="replace")
        if content_hash(slice_text) != r["stored_hash"]:
            mismatches += 1
    return mismatches > len(rows) // 2


def is_drifted(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_indexed: str,
    head: str,
    jump_horizon: int = 10,
    sample_size: int = 5,
) -> bool:
    """Return True if the index can't be incrementally updated from `last_indexed`."""
    if not _commit_exists(repo_root, last_indexed):
        return True
    if last_indexed == head:
        if _sampled_content_hash_mismatch(conn, repo_root, sample_size):
            return True
        return False
    distance = _commit_distance(repo_root, last_indexed, head)
    if distance is None:
        return True
    if distance > jump_horizon:
        return True
    if _sampled_content_hash_mismatch(conn, repo_root, sample_size):
        return True
    return False
