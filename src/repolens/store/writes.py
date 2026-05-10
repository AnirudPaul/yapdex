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
