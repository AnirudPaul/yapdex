"""`changes_since` — file-level delta from a cursor commit to last_indexed_commit.

Plan 03 ships file-level granularity (added/modified/deleted files plus
`added_symbols` for new files). Plan 04 will replace this with a semantic
delta that tracks renames and signature changes via L2 cache snapshots.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.incremental.diff import diff_files_between
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.tools.repo_overview import repo_overview
from repolens.server.types import ChangesDelta, CursorUnknown, SymbolRef


def changes_since(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_commit_hash: str,
) -> ChangesDelta | CursorUnknown:
    """Return a delta from `last_commit_hash` to `meta.last_indexed_commit`.

    On unknown cursor (not in `commit_history` and not currently indexed):
    return `CursorUnknown` with a `repo_overview` fallback so the AI can
    re-anchor.
    """
    head_row = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()
    head = head_row["value"] if head_row else None
    if head is None:
        return CursorUnknown(
            current_head="0" * 40,
            reason="rebuilt",
            fallback=repo_overview(conn),
        )

    if last_commit_hash == head:
        return ChangesDelta(
            from_commit=head, to_commit=head,
            added_files=[], modified_files=[], deleted_files=[], added_symbols=[],
        )

    # Validate cursor: must be in commit_history.
    in_history = conn.execute(
        "SELECT 1 FROM commit_history WHERE commit_hash = ?", (last_commit_hash,)
    ).fetchone() is not None
    if not in_history:
        oldest = conn.execute(
            "SELECT commit_hash FROM commit_history ORDER BY seq ASC LIMIT 1"
        ).fetchone()
        reason: str = "not_in_history"
        if oldest is not None:
            n = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
            if n >= 200:
                reason = "older_than_horizon"
        return CursorUnknown(
            current_head=head,
            reason=reason,
            fallback=repo_overview(conn),
        )

    # Cursor is good — compute file-level diff.
    try:
        entries = diff_files_between(repo_root, last_commit_hash, head)
    except Exception:
        return CursorUnknown(
            current_head=head, reason="rebuilt", fallback=repo_overview(conn),
        )

    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    for e in entries:
        if e.status == "A":
            added.append(e.path)
        elif e.status in ("M", "T"):
            modified.append(e.path)
        elif e.status == "D":
            deleted.append(e.path)
        elif e.status in ("R", "C"):
            added.append(e.path)
            if e.old_path is not None:
                deleted.append(e.old_path)

    added_symbols: list[SymbolRef] = []
    if added:
        placeholders = ",".join("?" * len(added))
        rows = conn.execute(
            f"""
            SELECT s.*, f.path AS path FROM symbols s
            JOIN files f ON f.id = s.file_id
            WHERE f.path IN ({placeholders})
            ORDER BY s.qualified_name LIMIT 200
            """,
            added,
        ).fetchall()
        added_symbols = [_row_to_symbol_ref(r) for r in rows]

    return ChangesDelta(
        from_commit=last_commit_hash,
        to_commit=head,
        added_files=added,
        modified_files=modified,
        deleted_files=deleted,
        added_symbols=added_symbols,
    )
