"""Snapshot writes must tolerate duplicate qualified_names within a commit.

Discovered Plan 07 dogfood: click v8.1.7 has duplicate qnames (e.g., @overload
typing stubs in click.decorators) that crashed `write_symbol_snapshots` with
UNIQUE constraint failures. Snapshot semantics are 'one current truth per
qname per commit' - duplicates in the source `symbols` table must be silently
collapsed, not crash.
"""
from __future__ import annotations

import pytest

from repolens.store.connection import open_store
from repolens.store.writes import write_symbol_snapshots


@pytest.fixture
def conn_with_dup_symbols(tmp_path):
    conn = open_store(tmp_path / "test.db")
    # Insert a file
    conn.execute(
        "INSERT INTO files (id, path, language, last_modified_commit, deleted) "
        "VALUES (1, 'a.py', 'python', 'C1', 0)"
    )
    # Two rows with the same (commit_hash, qualified_name) - legitimate when
    # source has e.g. `@overload`-decorated stubs, or `if sys.platform: def foo...`.
    base = {
        "file_id": 1, "name": "foo", "qualified_name": "pkg.mod.foo",
        "kind": "function", "signature": None,
        "byte_start": 0, "byte_end": 10, "line_start": 1, "line_end": 5,
        "content_hash": "h1", "commit_hash": "C1", "is_public": 1,
        "resolution": "full",
    }
    cols = ",".join(base)
    qs = ",".join(["?"] * len(base))
    conn.execute(f"INSERT INTO symbols ({cols}) VALUES ({qs})", tuple(base.values()))
    # Second row - identical key fields, different bytes (the overload case).
    row2 = {
        **base,
        "byte_start": 20, "byte_end": 30, "line_start": 10, "line_end": 14,
        "content_hash": "h2",
    }
    conn.execute(f"INSERT INTO symbols ({cols}) VALUES ({qs})", tuple(row2.values()))
    conn.commit()
    return conn


def test_write_symbol_snapshots_handles_duplicate_qnames(conn_with_dup_symbols):
    """Must not raise; must write exactly one snapshot row per (commit, qname)."""
    conn = conn_with_dup_symbols
    write_symbol_snapshots(conn, commit_hash="C1")
    rows = conn.execute(
        "SELECT COUNT(*) FROM symbol_snapshots "
        "WHERE commit_hash='C1' AND qualified_name='pkg.mod.foo'"
    ).fetchone()
    assert rows[0] == 1
