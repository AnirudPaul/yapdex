"""Insert/upsert helpers for the L1 index."""
from __future__ import annotations

import sqlite3


def insert_file(
    conn: sqlite3.Connection,
    *,
    path: str,
    language: str,
    commit_hash: str,
) -> int:
    cur = conn.execute(
        "INSERT INTO files (path, language, last_modified_commit) VALUES (?, ?, ?)",
        (path, language, commit_hash),
    )
    return cur.lastrowid


def insert_symbol(
    conn: sqlite3.Connection,
    *,
    file_id: int,
    name: str,
    qualified_name: str,
    kind: str,
    signature: str | None,
    byte_start: int,
    byte_end: int,
    line_start: int,
    line_end: int,
    content_hash: str,
    commit_hash: str,
    is_public: bool,
    resolution: str,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO symbols (
            file_id, name, qualified_name, kind, signature,
            byte_start, byte_end, line_start, line_end,
            content_hash, commit_hash, is_public, resolution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            file_id, name, qualified_name, kind, signature,
            byte_start, byte_end, line_start, line_end,
            content_hash, commit_hash, 1 if is_public else 0, resolution,
        ),
    )
    return cur.lastrowid


def insert_call(
    conn: sqlite3.Connection,
    *,
    caller_id: int,
    callee_id: int | None,
    callee_name: str,
    byte_start: int,
    byte_end: int,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO calls (caller_id, callee_id, callee_name, byte_start, byte_end)
        VALUES (?, ?, ?, ?, ?)
        """,
        (caller_id, callee_id, callee_name, byte_start, byte_end),
    )
    return cur.lastrowid


def insert_import(
    conn: sqlite3.Connection,
    *,
    file_id: int,
    module: str,
    imported_name: str | None,
    alias: str | None,
) -> int:
    cur = conn.execute(
        "INSERT INTO imports (file_id, module, imported_name, alias) VALUES (?, ?, ?, ?)",
        (file_id, module, imported_name, alias),
    )
    return cur.lastrowid


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


COMMIT_HISTORY_CAP: int = 200


def delete_file_and_all_records(conn: sqlite3.Connection, *, path: str) -> None:
    """Delete the row for `path` from `files` plus all dependent symbols/calls/imports.

    Foreign-key cascades are NOT relied on (FK ON DELETE CASCADE was not
    declared in the schema). We manually delete in reverse-dependency order.
    No-op if `path` is not in the index.
    """
    row = conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()
    if row is None:
        return
    file_id = row["id"]
    sym_rows = conn.execute(
        "SELECT id FROM symbols WHERE file_id=?", (file_id,)
    ).fetchall()
    sym_ids = [r["id"] for r in sym_rows]
    if sym_ids:
        placeholders = ",".join("?" * len(sym_ids))
        conn.execute(
            f"DELETE FROM calls WHERE caller_id IN ({placeholders})",
            sym_ids,
        )
        # Calls FROM other files where callee_id pointed at one of these symbols
        # become unresolved (NULL) — preserve the call edge but clear the FK.
        conn.execute(
            f"UPDATE calls SET callee_id = NULL WHERE callee_id IN ({placeholders})",
            sym_ids,
        )
    conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM imports WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM files WHERE id=?", (file_id,))


def append_commit_history(
    conn: sqlite3.Connection,
    *,
    commit_hash: str,
    indexed_at: int,
) -> None:
    """Append `commit_hash` to the rolling commit-history window.

    - If `commit_hash` already exists, updates `indexed_at` in place.
    - Caps the table at COMMIT_HISTORY_CAP rows (oldest evicted by `seq`).
    """
    conn.execute(
        "INSERT INTO commit_history (commit_hash, indexed_at) VALUES (?, ?) "
        "ON CONFLICT(commit_hash) DO UPDATE SET indexed_at=excluded.indexed_at",
        (commit_hash, indexed_at),
    )
    excess = conn.execute(
        "SELECT COUNT(*) FROM commit_history"
    ).fetchone()[0] - COMMIT_HISTORY_CAP
    if excess > 0:
        conn.execute(
            "DELETE FROM commit_history WHERE seq IN ("
            "  SELECT seq FROM commit_history ORDER BY seq ASC LIMIT ?"
            ")",
            (excess,),
        )
