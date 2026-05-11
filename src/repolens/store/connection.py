"""Open + migrate the SQLite store."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.store.schema import SCHEMA_STATEMENTS, SCHEMA_VERSION


class SchemaTooNewError(RuntimeError):
    """Raised when the on-disk schema_version is newer than this binary supports."""


# Per-version migration steps. Each entry is the SQL to run when migrating
# FROM that version to the next. Keys are integers; the value is a list of
# `executescript`-compatible strings.
_MIGRATIONS: dict[int, list[str]] = {
    1: [
        """
        CREATE TABLE IF NOT EXISTS commit_history (
            seq         INTEGER PRIMARY KEY,
            commit_hash TEXT UNIQUE NOT NULL,
            indexed_at  INTEGER NOT NULL
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_commit_history_hash ON commit_history(commit_hash);",
    ],
    2: [
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
            name,
            qualified_name,
            signature,
            content='symbols',
            content_rowid='id',
            tokenize='porter'
        );
        """,
        # Backfill: rebuild FTS index from existing symbols rows.
        "INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild');",
    ],
    3: [
        """
        CREATE TABLE IF NOT EXISTS semantic_cache (
            content_hash    TEXT PRIMARY KEY,
            summary         TEXT NOT NULL,
            role_tags       TEXT NOT NULL,
            side_effects    TEXT,
            confidence      REAL NOT NULL,
            generated_at    INTEGER NOT NULL,
            generator_model TEXT NOT NULL
        );
        """,
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS semantic_cache_fts USING fts5(
            summary,
            content='semantic_cache',
            content_rowid='rowid',
            tokenize='porter'
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS l2_queue (
            content_hash TEXT PRIMARY KEY,
            enqueued_at  INTEGER NOT NULL,
            attempts     INTEGER NOT NULL DEFAULT 0,
            last_error   TEXT
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_l2_queue_attempts ON l2_queue(attempts, enqueued_at);",
    ],
    4: [
        """
        CREATE TABLE IF NOT EXISTS symbol_snapshots (
            commit_hash    TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            content_hash   TEXT NOT NULL,
            signature      TEXT,
            file_path      TEXT NOT NULL,
            kind           TEXT NOT NULL,
            is_public      INTEGER NOT NULL,
            PRIMARY KEY (commit_hash, qualified_name)
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_snap_commit ON symbol_snapshots(commit_hash);",
        "CREATE INDEX IF NOT EXISTS idx_snap_qname ON symbol_snapshots(qualified_name);",
        "CREATE INDEX IF NOT EXISTS idx_snap_content_hash ON symbol_snapshots(content_hash);",
        """
        CREATE TABLE IF NOT EXISTS call_snapshots (
            commit_hash   TEXT NOT NULL,
            caller_qname  TEXT NOT NULL,
            callee_qname  TEXT NOT NULL,
            PRIMARY KEY (commit_hash, caller_qname, callee_qname)
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_callsnap_commit ON call_snapshots(commit_hash);",
    ],
}


def _apply_migrations(conn: sqlite3.Connection, from_version: int) -> None:
    cur = conn.cursor()
    v = from_version
    while v < SCHEMA_VERSION:
        steps = _MIGRATIONS.get(v)
        if steps is None:
            raise SchemaTooNewError(
                f"no migration from schema {v} to {v + 1}; "
                "run 'repolens reindex --rebuild'."
            )
        for stmt in steps:
            cur.executescript(stmt)
        v += 1
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def open_store(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite store at `path`.

    - Creates parent dir if missing.
    - Applies schema on first open.
    - Migrates older schemas forward when possible.
    - Enables WAL journaling.
    - Sets row_factory to sqlite3.Row.
    - Raises SchemaTooNewError if the on-disk schema_version > SCHEMA_VERSION
      or if no migration path is registered.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")

    if is_new:
        cur = conn.cursor()
        for stmt in SCHEMA_STATEMENTS:
            cur.executescript(stmt)
        conn.commit()
        return conn

    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    on_disk = int(row["value"]) if row else 0
    if on_disk > SCHEMA_VERSION:
        conn.close()
        raise SchemaTooNewError(
            f"index.db schema_version={on_disk} > supported {SCHEMA_VERSION}; upgrade repolens."
        )
    if on_disk < SCHEMA_VERSION:
        try:
            _apply_migrations(conn, on_disk)
        except SchemaTooNewError:
            conn.close()
            raise
    return conn
