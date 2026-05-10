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
