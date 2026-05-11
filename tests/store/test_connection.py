import sqlite3
from pathlib import Path

import pytest

from repolens.store.connection import (
    SchemaTooNewError,
    open_store,
)
from repolens.store.schema import SCHEMA_VERSION


def test_open_creates_db_file(tmp_db_path: Path):
    assert not tmp_db_path.exists()
    conn = open_store(tmp_db_path)
    try:
        assert tmp_db_path.exists()
    finally:
        conn.close()


def test_open_applies_schema(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        rows = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchall()
        assert len(rows) == 1
        assert int(rows[0]["value"]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_open_is_idempotent(tmp_db_path: Path):
    open_store(tmp_db_path).close()
    conn2 = open_store(tmp_db_path)
    try:
        rows = conn2.execute("SELECT value FROM meta WHERE key='schema_version'").fetchall()
        assert int(rows[0]["value"]) == SCHEMA_VERSION
    finally:
        conn2.close()


def test_open_enables_wal(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        conn.close()


def test_open_rejects_future_schema_version(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='schema_version'",
        (str(SCHEMA_VERSION + 99),),
    )
    conn.commit()
    conn.close()

    with pytest.raises(SchemaTooNewError):
        open_store(tmp_db_path)


def test_row_factory_is_row(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        assert conn.row_factory is sqlite3.Row
    finally:
        conn.close()


def test_open_rejects_old_schema_version(tmp_db_path: Path):
    """Schema versions older than any registered migration must error."""
    conn = open_store(tmp_db_path)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='schema_version'",
        ("0",),  # no migration registered for 0 → 1
    )
    conn.commit()
    conn.close()

    with pytest.raises(SchemaTooNewError):
        open_store(tmp_db_path)


def test_open_migrates_v1_to_v2(tmp_db_path: Path):
    """A db that was created at schema_version=1 should auto-migrate to 2 on open."""
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '1');
        CREATE TABLE files (
            id                   INTEGER PRIMARY KEY,
            path                 TEXT UNIQUE NOT NULL,
            language             TEXT NOT NULL,
            last_modified_commit TEXT NOT NULL,
            deleted              INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE symbols (
            id              INTEGER PRIMARY KEY,
            file_id         INTEGER NOT NULL REFERENCES files(id),
            name            TEXT NOT NULL,
            qualified_name  TEXT NOT NULL,
            kind            TEXT NOT NULL,
            signature       TEXT,
            byte_start      INTEGER NOT NULL,
            byte_end        INTEGER NOT NULL,
            line_start      INTEGER NOT NULL,
            line_end        INTEGER NOT NULL,
            content_hash    TEXT NOT NULL,
            commit_hash     TEXT NOT NULL,
            is_public       INTEGER NOT NULL DEFAULT 1,
            resolution      TEXT NOT NULL DEFAULT 'full'
        );
        CREATE TABLE calls (
            id           INTEGER PRIMARY KEY,
            caller_id    INTEGER NOT NULL REFERENCES symbols(id),
            callee_id    INTEGER REFERENCES symbols(id),
            callee_name  TEXT NOT NULL,
            byte_start   INTEGER NOT NULL,
            byte_end     INTEGER NOT NULL
        );
        CREATE TABLE imports (
            id             INTEGER PRIMARY KEY,
            file_id        INTEGER NOT NULL REFERENCES files(id),
            module         TEXT NOT NULL,
            imported_name  TEXT,
            alias          TEXT
        );
        CREATE TABLE errors (
            id           INTEGER PRIMARY KEY,
            occurred_at  INTEGER NOT NULL,
            file_path    TEXT,
            error_type   TEXT NOT NULL,
            message      TEXT NOT NULL,
            traceback    TEXT
        );
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='commit_history'"
        ).fetchall()
        assert len(rows) == 1
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_open_migrates_v2_to_v3(tmp_db_path: Path):
    """A db at schema_version=2 should auto-migrate to 3 (adds symbols_fts)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '2');
        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            signature TEXT,
            byte_start INTEGER NOT NULL,
            byte_end INTEGER NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            commit_hash TEXT NOT NULL,
            is_public INTEGER NOT NULL DEFAULT 1,
            resolution TEXT NOT NULL DEFAULT 'full'
        );
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE name='symbols_fts'"
        ).fetchall()
        assert len(rows) == 1
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_open_migrates_v3_to_v4(tmp_db_path: Path):
    """A db at schema_version=3 should auto-migrate to 4 (adds L2 tables)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '3');
        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            signature TEXT,
            byte_start INTEGER NOT NULL,
            byte_end INTEGER NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            commit_hash TEXT NOT NULL,
            is_public INTEGER NOT NULL DEFAULT 1,
            resolution TEXT NOT NULL DEFAULT 'full'
        );
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        for table in ("semantic_cache", "semantic_cache_fts", "l2_queue"):
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE name=?", (table,)
            ).fetchall()
            assert len(rows) == 1, f"missing {table} after v3→v4 migration"
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_open_migrates_v4_to_v5(tmp_db_path: Path):
    """A db at schema_version=4 should auto-migrate to 5 (adds snapshot tables)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '4');
        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            signature TEXT,
            byte_start INTEGER NOT NULL,
            byte_end INTEGER NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            commit_hash TEXT NOT NULL,
            is_public INTEGER NOT NULL DEFAULT 1,
            resolution TEXT NOT NULL DEFAULT 'full'
        );
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        for table in ("symbol_snapshots", "call_snapshots"):
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE name=?", (table,)
            ).fetchall()
            assert len(rows) == 1, f"missing {table} after v4→v5 migration"
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()
