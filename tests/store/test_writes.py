from pathlib import Path

from repolens.store.connection import open_store
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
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


def test_delete_file_cascades_symbols_calls_imports(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        sid = insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None, byte_start=0, byte_end=10,
            line_start=1, line_end=1, content_hash="d" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        insert_call(
            conn, caller_id=sid, callee_id=None, callee_name="bar",
            byte_start=5, byte_end=8,
        )
        insert_import(conn, file_id=fid, module="os", imported_name="path", alias=None)

        delete_file_and_all_records(conn, path="x.py")

        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0
    finally:
        conn.close()


def test_delete_file_no_op_if_missing(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        delete_file_and_all_records(conn, path="ghost.py")  # Should not raise.
    finally:
        conn.close()


def test_append_commit_history_records(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=1000)
        append_commit_history(conn, commit_hash="b" * 40, indexed_at=1001)
        rows = conn.execute(
            "SELECT commit_hash, indexed_at FROM commit_history ORDER BY seq"
        ).fetchall()
        assert [r["commit_hash"] for r in rows] == ["a" * 40, "b" * 40]
    finally:
        conn.close()


def test_append_commit_history_dedup(tmp_db_path: Path):
    """Same commit_hash inserted twice keeps one row, updates indexed_at."""
    conn = open_store(tmp_db_path)
    try:
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=1000)
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=2000)
        rows = conn.execute(
            "SELECT * FROM commit_history WHERE commit_hash=?", ("a" * 40,)
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["indexed_at"] == 2000
    finally:
        conn.close()


def test_append_commit_history_caps_at_200(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        for i in range(210):
            append_commit_history(conn, commit_hash=f"{i:040x}", indexed_at=i)
        n = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n == 200
        # Oldest 10 evicted.
        oldest = conn.execute(
            "SELECT commit_hash FROM commit_history ORDER BY seq ASC LIMIT 1"
        ).fetchone()
        assert oldest["commit_hash"] == f"{10:040x}"
    finally:
        conn.close()


def test_inserted_symbol_is_searchable_via_fts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="rate_limit", qualified_name="x.rate_limit",
            kind="function", signature="def rate_limit(req) -> bool",
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="d" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        # Rebuild FTS so the row is searchable.
        conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE id IN ("
            "  SELECT rowid FROM symbols_fts WHERE symbols_fts MATCH 'rate'"
            ")"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["qualified_name"] == "x.rate_limit"
    finally:
        conn.close()
