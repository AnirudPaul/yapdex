"""`changes_since` — delta from a cursor commit to last_indexed_commit.

When BOTH endpoint commits have snapshot rows in `symbol_snapshots` /
`call_snapshots` (which Plan-05 writes on every reindex, capped by the
commit_history rolling window), returns the rich structural delta: rename
detection, signature changes, added/removed edges, added/removed symbols.

Otherwise (older cursor, or first run before Plan-05 was active), falls back
to the Plan-03 file-level delta (added/modified/deleted files plus the
currently-indexed symbols for added files).

On unknown cursor (not in commit_history): returns CursorUnknown with a
repo_overview fallback so the AI can re-anchor.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.delta.compute import compute_delta
from repolens.incremental.diff import diff_files_between
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.tools.repo_overview import repo_overview
from repolens.server.types import (
    ChangesDelta,
    CursorUnknown,
    EdgeChange,
    Provenance,
    SignatureChange,
    SymbolRef,
    SymbolRename,
)


def changes_since(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_commit_hash: str,
) -> ChangesDelta | CursorUnknown:
    """Return a delta from `last_commit_hash` to `meta.last_indexed_commit`."""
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

    try:
        entries = diff_files_between(repo_root, last_commit_hash, head)
    except Exception:
        return CursorUnknown(
            current_head=head, reason="rebuilt", fallback=repo_overview(conn),
        )

    added_files: list[str] = []
    modified_files: list[str] = []
    deleted_files: list[str] = []
    for e in entries:
        if e.status == "A":
            added_files.append(e.path)
        elif e.status in ("M", "T"):
            modified_files.append(e.path)
        elif e.status == "D":
            deleted_files.append(e.path)
        elif e.status in ("R", "C"):
            added_files.append(e.path)
            if e.old_path is not None:
                deleted_files.append(e.old_path)

    has_from = conn.execute(
        "SELECT 1 FROM symbol_snapshots WHERE commit_hash = ? LIMIT 1",
        (last_commit_hash,),
    ).fetchone() is not None
    has_to = conn.execute(
        "SELECT 1 FROM symbol_snapshots WHERE commit_hash = ? LIMIT 1",
        (head,),
    ).fetchone() is not None

    added_symbols_ref: list[SymbolRef] = []
    removed_symbols_ref: list[SymbolRef] = []
    renames: list[SymbolRename] = []
    signature_changes: list[SignatureChange] = []
    added_edges: list[EdgeChange] = []
    removed_edges: list[EdgeChange] = []

    if has_from and has_to:
        delta = compute_delta(conn, from_commit=last_commit_hash, to_commit=head)
        added_symbols_ref = [_snapshot_dict_to_symbol_ref(r, head) for r in delta["added_symbols"]]
        removed_symbols_ref = [
            _snapshot_dict_to_symbol_ref(r, last_commit_hash) for r in delta["removed_symbols"]
        ]
        renames = [SymbolRename(**r) for r in delta["renames"]]
        signature_changes = [SignatureChange(**s) for s in delta["signature_changes"]]
        added_edges = [EdgeChange(**e) for e in delta["added_edges"]]
        removed_edges = [EdgeChange(**e) for e in delta["removed_edges"]]
    else:
        # Plan-03 fallback: added_symbols from current state for added files.
        if added_files:
            placeholders = ",".join("?" * len(added_files))
            rows = conn.execute(
                f"""
                SELECT s.*, f.path AS path FROM symbols s
                JOIN files f ON f.id = s.file_id
                WHERE f.path IN ({placeholders})
                ORDER BY s.qualified_name LIMIT 200
                """,
                added_files,
            ).fetchall()
            added_symbols_ref = [_row_to_symbol_ref(r) for r in rows]

    return ChangesDelta(
        from_commit=last_commit_hash,
        to_commit=head,
        added_files=added_files,
        modified_files=modified_files,
        deleted_files=deleted_files,
        added_symbols=added_symbols_ref,
        removed_symbols=removed_symbols_ref,
        renames=renames,
        signature_changes=signature_changes,
        added_edges=added_edges,
        removed_edges=removed_edges,
    )


def _snapshot_dict_to_symbol_ref(d: dict, commit_hash: str) -> SymbolRef:
    """Convert a delta-computer symbol dict into a SymbolRef.

    Snapshot rows don't carry byte ranges or line numbers — those live in the
    current `symbols` table only. For removed symbols we provide best-effort
    provenance (zero byte range, commit_hash from the snapshot).
    """
    return SymbolRef(
        name=d["qualified_name"].rsplit(".", 1)[-1],
        qualified_name=d["qualified_name"],
        kind=d.get("kind", "function"),
        signature=d.get("signature"),
        is_public=bool(d.get("is_public", True)),
        resolution="full",
        provenance=Provenance(
            file=d.get("file_path", "?"),
            byte_start=0,
            byte_end=1,
            line_start=1,
            line_end=1,
            content_hash=d.get("content_hash", "0" * 64),
            commit_hash=commit_hash,
        ),
    )
