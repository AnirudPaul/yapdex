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
    """User downgraded repolens; on-disk schema is older than supported."""
    conn = open_store(tmp_db_path)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='schema_version'",
        ("0",),  # any value < SCHEMA_VERSION triggers the rejection branch
    )
    conn.commit()
    conn.close()

    with pytest.raises(SchemaTooNewError):
        open_store(tmp_db_path)
