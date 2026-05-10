"""Insert/upsert helpers for the L1 index."""
from __future__ import annotations

import json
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


L2_MAX_ATTEMPTS: int = 5


def upsert_semantic_cache(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
    summary: str,
    role_tags: list[str],
    side_effects: list[str] | None,
    confidence: float,
    generated_at: int,
    generator_model: str,
) -> None:
    conn.execute(
        """
        INSERT INTO semantic_cache (
            content_hash, summary, role_tags, side_effects,
            confidence, generated_at, generator_model
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(content_hash) DO UPDATE SET
            summary = excluded.summary,
            role_tags = excluded.role_tags,
            side_effects = excluded.side_effects,
            confidence = excluded.confidence,
            generated_at = excluded.generated_at,
            generator_model = excluded.generator_model
        """,
        (
            content_hash, summary,
            json.dumps(list(role_tags)),
            json.dumps(list(side_effects)) if side_effects is not None else None,
            float(confidence), int(generated_at), generator_model,
        ),
    )


def enqueue_l2(conn: sqlite3.Connection, *, content_hash: str, enqueued_at: int) -> None:
    """Add `content_hash` to the work queue. No-op if already queued."""
    conn.execute(
        "INSERT OR IGNORE INTO l2_queue (content_hash, enqueued_at) VALUES (?, ?)",
        (content_hash, int(enqueued_at)),
    )


def dequeue_l2(conn: sqlite3.Connection) -> str | None:
    """Return the next content_hash to process. Skips entries past L2_MAX_ATTEMPTS."""
    row = conn.execute(
        """
        SELECT content_hash FROM l2_queue
        WHERE attempts < ?
        ORDER BY attempts ASC, enqueued_at ASC
        LIMIT 1
        """,
        (L2_MAX_ATTEMPTS,),
    ).fetchone()
    return row["content_hash"] if row else None


def mark_l2_failed(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
    error: str,
) -> None:
    conn.execute(
        "UPDATE l2_queue SET attempts = attempts + 1, last_error = ? "
        "WHERE content_hash = ?",
        (error, content_hash),
    )


def mark_l2_done(conn: sqlite3.Connection, *, content_hash: str) -> None:
    """Remove a successfully-generated entry from the queue."""
    conn.execute("DELETE FROM l2_queue WHERE content_hash = ?", (content_hash,))


def get_l2_pending_count(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM l2_queue WHERE attempts < ?",
        (L2_MAX_ATTEMPTS,),
    ).fetchone()
    return int(row["n"])
