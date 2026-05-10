from pathlib import Path

from repolens.store.connection import open_store
from repolens.store.writes import (
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
)


def test_insert_file_returns_id(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="pkg/auth.py", language="python", commit_hash="a" * 40)
        assert isinstance(fid, int) and fid > 0
        row = conn.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        assert row["path"] == "pkg/auth.py"
        assert row["language"] == "python"
    finally:
        conn.close()


def test_insert_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        sid = insert_symbol(
            conn,
            file_id=fid,
            name="foo",
            qualified_name="x.foo",
            kind="function",
            signature="foo() -> int",
            byte_start=0,
            byte_end=20,
            line_start=1,
            line_end=2,
            content_hash="c" * 64,
            commit_hash="b" * 40,
            is_public=True,
            resolution="full",
        )
        assert isinstance(sid, int)
        row = conn.execute("SELECT * FROM symbols WHERE id=?", (sid,)).fetchone()
        assert row["qualified_name"] == "x.foo"
        assert row["is_public"] == 1
    finally:
        conn.close()


def test_insert_call_with_unresolved_callee(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        sid = insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None, byte_start=0, byte_end=10,
            line_start=1, line_end=1, content_hash="d" * 64, commit_hash="b" * 40,
            is_public=True, resolution="full",
        )
        cid = insert_call(
            conn, caller_id=sid, callee_id=None, callee_name="bar",
            byte_start=5, byte_end=8,
        )
        assert isinstance(cid, int)
        row = conn.execute("SELECT * FROM calls WHERE id=?", (cid,)).fetchone()
        assert row["callee_id"] is None
        assert row["callee_name"] == "bar"
    finally:
        conn.close()


def test_insert_import(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        iid = insert_import(conn, file_id=fid, module="os", imported_name="path", alias=None)
        row = conn.execute("SELECT * FROM imports WHERE id=?", (iid,)).fetchone()
        assert row["module"] == "os"
        assert row["imported_name"] == "path"
    finally:
        conn.close()


def test_set_meta_upserts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        set_meta(conn, "last_indexed_commit", "abc")
        set_meta(conn, "last_indexed_commit", "def")
        row = conn.execute("SELECT value FROM meta WHERE key='last_indexed_commit'").fetchone()
        assert row["value"] == "def"
    finally:
        conn.close()
