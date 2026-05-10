"""Open + migrate the SQLite store."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.store.schema import SCHEMA_STATEMENTS, SCHEMA_VERSION


class SchemaTooNewError(RuntimeError):
    """Raised when the on-disk schema_version is newer than this binary supports."""


def open_store(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite store at `path`.

    - Creates parent dir if missing.
    - Applies schema on first open.
    - Enables WAL journaling.
    - Sets row_factory to sqlite3.Row.
    - Raises SchemaTooNewError if the on-disk schema_version > SCHEMA_VERSION.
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
        conn.close()
        raise SchemaTooNewError(
            f"index.db schema_version={on_disk} < {SCHEMA_VERSION}; run 'repolens reindex --rebuild'."
        )
    return conn
