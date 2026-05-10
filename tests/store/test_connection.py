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
