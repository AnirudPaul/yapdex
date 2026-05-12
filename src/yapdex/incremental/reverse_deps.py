"""Compute the reverse-dependency closure for a set of changed files.

Given files {F1, F2, ...}, return all files that should be reparsed:
- The changed files themselves.
- Files containing symbols that CALL into any symbol defined in a changed file.

This is intentionally one-hop. Multi-hop closure (callers of callers ...)
is overkill for v1: a symbol's transitive callers don't need to re-parse
unless the immediate caller's signature also changed.
"""
from __future__ import annotations

import sqlite3


def compute_reverse_deps(
    conn: sqlite3.Connection,
    *,
    changed_files: set[str],
) -> set[str]:
    """Return the set of files that must be reparsed given `changed_files`."""
    if not changed_files:
        return set()

    placeholders = ",".join("?" * len(changed_files))
    rows = conn.execute(
        f"""
        SELECT DISTINCT caller_file.path AS path
        FROM symbols callee
        JOIN files callee_file ON callee_file.id = callee.file_id
        JOIN calls c ON c.callee_id = callee.id
        JOIN symbols caller ON caller.id = c.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        WHERE callee_file.path IN ({placeholders})
        """,
        list(changed_files),
    ).fetchall()
    deps = {r["path"] for r in rows}
    deps.update(changed_files)
    return deps
