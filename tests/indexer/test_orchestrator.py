import sqlite3
from pathlib import Path

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store


def test_full_reindex_populates_files_symbols(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(
        repo_root=tiny_repo_path,
        db_path=tmp_db_path,
        commit_hash="0" * 40,
    )
    conn = open_store(tmp_db_path)
    try:
        n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        assert n_files >= 3
        assert n_symbols > 0
    finally:
        conn.close()


def test_calls_callee_id_resolves_within_repo(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(repo_root=tiny_repo_path, db_path=tmp_db_path, commit_hash="0" * 40)
    conn: sqlite3.Connection = open_store(tmp_db_path)
    try:
        rows = conn.execute("""
            SELECT s_caller.qualified_name AS caller_qn,
                   c.callee_name,
                   c.callee_id,
                   s_callee.qualified_name AS callee_qn
            FROM calls c
            JOIN symbols s_caller ON s_caller.id = c.caller_id
            LEFT JOIN symbols s_callee ON s_callee.id = c.callee_id
        """).fetchall()
        login_to_auth = [
            r for r in rows
            if r["caller_qn"] == "main.login_view"
            and (r["callee_qn"] or "").endswith("authenticate")
        ]
        assert login_to_auth
        assert login_to_auth[0]["callee_id"] is not None
    finally:
        conn.close()


def test_meta_last_indexed_commit_is_set(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(repo_root=tiny_repo_path, db_path=tmp_db_path, commit_hash="abc" + "0" * 37)
    conn = open_store(tmp_db_path)
    try:
        v = conn.execute("SELECT value FROM meta WHERE key='last_indexed_commit'").fetchone()
        assert v["value"] == "abc" + "0" * 37
    finally:
        conn.close()
