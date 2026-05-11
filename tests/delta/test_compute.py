"""Unit tests for the delta computer. Seeds snapshot rows directly."""
from pathlib import Path

from repolens.delta.compute import compute_delta
from repolens.store.connection import open_store


def _seed_symbol_snapshot(
    conn,
    commit_hash,
    rows: list[dict],
) -> None:
    for r in rows:
        conn.execute(
            "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
            "signature, file_path, kind, is_public) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (commit_hash, r["qualified_name"], r["content_hash"], r.get("signature"),
             r["file_path"], r.get("kind", "function"), 1 if r.get("is_public", True) else 0),
        )
    conn.commit()


def _seed_call_snapshot(
    conn, commit_hash, edges: list[tuple[str, str]],
) -> None:
    for caller, callee in edges:
        conn.execute(
            "INSERT INTO call_snapshots(commit_hash, caller_qname, callee_qname) "
            "VALUES (?, ?, ?)",
            (commit_hash, caller, callee),
        )
    conn.commit()


def test_compute_delta_added_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
            {"qualified_name": "x.bar", "content_hash": "h2", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        added_qnames = {s["qualified_name"] for s in delta["added_symbols"]}
        assert "x.bar" in added_qnames
        assert delta["removed_symbols"] == []
        assert delta["renames"] == []
        assert delta["signature_changes"] == []
    finally:
        conn.close()


def test_compute_delta_removed_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
            {"qualified_name": "x.bar", "content_hash": "h2", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        removed_qnames = {s["qualified_name"] for s in delta["removed_symbols"]}
        assert "x.bar" in removed_qnames
        assert delta["added_symbols"] == []
    finally:
        conn.close()


def test_compute_delta_rename_via_content_hash_match(tmp_db_path: Path):
    """Same content_hash in both commits but different qnames → it's a rename."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.old_name", "content_hash": "samehash", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.new_name", "content_hash": "samehash", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert delta["added_symbols"] == []
        assert delta["removed_symbols"] == []
        assert len(delta["renames"]) == 1
        r = delta["renames"][0]
        assert r["from_qualified_name"] == "x.old_name"
        assert r["to_qualified_name"] == "x.new_name"
    finally:
        conn.close()


def test_compute_delta_signature_change(tmp_db_path: Path):
    """Same qname, different content_hash AND different signature → SignatureChange."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1",
             "signature": "def foo(a)", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h2",
             "signature": "def foo(a, b)", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert len(delta["signature_changes"]) == 1
        sc = delta["signature_changes"][0]
        assert sc["qualified_name"] == "x.foo"
        assert sc["from_signature"] == "def foo(a)"
        assert sc["to_signature"] == "def foo(a, b)"
    finally:
        conn.close()


def test_compute_delta_body_change_no_signature_change_not_surfaced(tmp_db_path: Path):
    """If only the body changed but signature didn't, we don't surface anything."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1",
             "signature": "def foo()", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h2",
             "signature": "def foo()", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert delta["signature_changes"] == []
        assert delta["added_symbols"] == []
        assert delta["removed_symbols"] == []
    finally:
        conn.close()


def test_compute_delta_added_and_removed_edges(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.f", "content_hash": "fh", "file_path": "x.py"},
            {"qualified_name": "x.g", "content_hash": "gh", "file_path": "x.py"},
            {"qualified_name": "x.h", "content_hash": "hh", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.f", "content_hash": "fh", "file_path": "x.py"},
            {"qualified_name": "x.g", "content_hash": "gh", "file_path": "x.py"},
            {"qualified_name": "x.h", "content_hash": "hh", "file_path": "x.py"},
        ])
        _seed_call_snapshot(conn, "a" * 40, [("x.f", "x.g")])
        _seed_call_snapshot(conn, "b" * 40, [("x.f", "x.h")])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        added = {(e["caller_qualified_name"], e["callee_qualified_name"])
                 for e in delta["added_edges"]}
        removed = {(e["caller_qualified_name"], e["callee_qualified_name"])
                   for e in delta["removed_edges"]}
        assert ("x.f", "x.h") in added
        assert ("x.f", "x.g") in removed
    finally:
        conn.close()
