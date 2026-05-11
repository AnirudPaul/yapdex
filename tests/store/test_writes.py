import json
from pathlib import Path

from repolens.store.connection import open_store
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
    dequeue_l2,
    enqueue_l2,
    get_l2_pending_count,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    mark_l2_failed,
    set_meta,
    upsert_semantic_cache,
    write_call_snapshots,
    write_symbol_snapshots,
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


def test_upsert_semantic_cache_inserts_and_replaces(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        upsert_semantic_cache(
            conn, content_hash="a" * 64,
            summary="Validates user credentials.",
            role_tags=["auth", "validator"],
            side_effects=["db_read"],
            confidence=0.82,
            generated_at=1000,
            generator_model="ollama:qwen2.5:7b",
        )
        row = conn.execute(
            "SELECT * FROM semantic_cache WHERE content_hash=?", ("a" * 64,)
        ).fetchone()
        assert row["summary"] == "Validates user credentials."
        assert json.loads(row["role_tags"]) == ["auth", "validator"]
        assert row["confidence"] == 0.82

        upsert_semantic_cache(
            conn, content_hash="a" * 64,
            summary="A different summary.",
            role_tags=["validator"],
            side_effects=[],
            confidence=0.5,
            generated_at=2000,
            generator_model="ollama:qwen2.5:7b",
        )
        row = conn.execute(
            "SELECT * FROM semantic_cache WHERE content_hash=?", ("a" * 64,)
        ).fetchone()
        assert row["summary"] == "A different summary."
        assert row["confidence"] == 0.5
    finally:
        conn.close()


def test_enqueue_l2_adds_row(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="b" * 64, enqueued_at=100)
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()
        assert row["enqueued_at"] == 100
        assert row["attempts"] == 0
    finally:
        conn.close()


def test_enqueue_l2_idempotent(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=100)
        conn.execute(
            "UPDATE l2_queue SET attempts=2 WHERE content_hash=?", ("c" * 64,)
        )
        conn.commit()
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=200)
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("c" * 64,)
        ).fetchone()
        assert row["attempts"] == 2
        assert row["enqueued_at"] == 100
    finally:
        conn.close()


def test_dequeue_l2_returns_oldest_lowest_attempts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="a" * 64, enqueued_at=100)
        enqueue_l2(conn, content_hash="b" * 64, enqueued_at=50)
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=200)
        conn.execute(
            "UPDATE l2_queue SET attempts=1 WHERE content_hash=?", ("a" * 64,)
        )
        conn.commit()
        first = dequeue_l2(conn)
        assert first == "b" * 64
    finally:
        conn.close()


def test_dequeue_l2_empty_returns_none(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        assert dequeue_l2(conn) is None
    finally:
        conn.close()


def test_mark_l2_failed_increments_attempts_and_records_error(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="d" * 64, enqueued_at=100)
        mark_l2_failed(conn, content_hash="d" * 64, error="connection refused")
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("d" * 64,)
        ).fetchone()
        assert row["attempts"] == 1
        assert row["last_error"] == "connection refused"
    finally:
        conn.close()


def test_dequeue_l2_drops_after_too_many_attempts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="e" * 64, enqueued_at=100)
        for _ in range(5):
            mark_l2_failed(conn, content_hash="e" * 64, error="boom")
        from repolens.store.writes import L2_MAX_ATTEMPTS
        assert L2_MAX_ATTEMPTS == 5
        assert dequeue_l2(conn) is None
    finally:
        conn.close()


def test_get_l2_pending_count(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="x" * 64, enqueued_at=1)
        enqueue_l2(conn, content_hash="y" * 64, enqueued_at=2)
        enqueue_l2(conn, content_hash="z" * 64, enqueued_at=3)
        for _ in range(5):
            mark_l2_failed(conn, content_hash="z" * 64, error="boom")
        assert get_l2_pending_count(conn) == 2
    finally:
        conn.close()


def test_write_symbol_snapshots_captures_current_symbols(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature="def foo()",
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="c" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        write_symbol_snapshots(conn, commit_hash="a" * 40)

        row = conn.execute(
            "SELECT * FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            ("a" * 40, "x.foo"),
        ).fetchone()
        assert row is not None
        assert row["content_hash"] == "c" * 64
        assert row["signature"] == "def foo()"
        assert row["file_path"] == "x.py"
        assert row["kind"] == "function"
        assert row["is_public"] == 1
    finally:
        conn.close()


def test_write_symbol_snapshots_is_idempotent(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None,
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="c" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        write_symbol_snapshots(conn, commit_hash="a" * 40)
        write_symbol_snapshots(conn, commit_hash="a" * 40)
        n = conn.execute(
            "SELECT COUNT(*) FROM symbol_snapshots WHERE commit_hash=?", ("a" * 40,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()


def test_write_call_snapshots_captures_resolved_calls_only(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        sid_a = insert_symbol(
            conn, file_id=fid, name="a", qualified_name="x.a",
            kind="function", signature=None,
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="aa" * 32, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        sid_b = insert_symbol(
            conn, file_id=fid, name="b", qualified_name="x.b",
            kind="function", signature=None,
            byte_start=10, byte_end=20, line_start=2, line_end=2,
            content_hash="bb" * 32, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        insert_call(conn, caller_id=sid_a, callee_id=sid_b, callee_name="b",
                    byte_start=5, byte_end=8)
        insert_call(conn, caller_id=sid_a, callee_id=None,
                    callee_name="external_thing", byte_start=6, byte_end=9)

        write_call_snapshots(conn, commit_hash="a" * 40)

        rows = conn.execute(
            "SELECT caller_qname, callee_qname FROM call_snapshots WHERE commit_hash=?",
            ("a" * 40,),
        ).fetchall()
        pairs = {(r["caller_qname"], r["callee_qname"]) for r in rows}
        assert ("x.a", "x.b") in pairs
        assert len(pairs) == 1
    finally:
        conn.close()


def test_append_commit_history_cascades_snapshot_eviction(tmp_db_path: Path):
    """When commit_history evicts a row, that commit's snapshots must go too."""
    conn = open_store(tmp_db_path)
    try:
        for i in range(5):
            ch = f"{i:040x}"
            conn.execute(
                "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
                "signature, file_path, kind, is_public) VALUES (?, 'q', 'h', NULL, 'p', 'function', 1)",
                (ch,),
            )
            conn.execute(
                "INSERT INTO call_snapshots(commit_hash, caller_qname, callee_qname) "
                "VALUES (?, 'x.a', 'x.b')",
                (ch,),
            )
            append_commit_history(conn, commit_hash=ch, indexed_at=i)
        from repolens.store.writes import COMMIT_HISTORY_CAP
        for i in range(5, COMMIT_HISTORY_CAP + 3):
            ch = f"{i:040x}"
            append_commit_history(conn, commit_hash=ch, indexed_at=i)
        for i in range(3):
            ch = f"{i:040x}"
            sym = conn.execute(
                "SELECT 1 FROM symbol_snapshots WHERE commit_hash=?", (ch,)
            ).fetchone()
            calls = conn.execute(
                "SELECT 1 FROM call_snapshots WHERE commit_hash=?", (ch,)
            ).fetchone()
            assert sym is None, f"symbol_snapshots for {ch} not evicted"
            assert calls is None, f"call_snapshots for {ch} not evicted"
    finally:
        conn.close()
