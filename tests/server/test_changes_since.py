import subprocess
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.reindex import incremental_reindex
from repolens.server.tools.changes_since import changes_since
from repolens.server.types import ChangesDelta, CursorUnknown
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def _git_commit(repo: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )


def test_changes_since_unknown_cursor_returns_cursor_unknown(indexed_repo):
    repo, conn = indexed_repo
    res = changes_since(conn, repo_root=repo, last_commit_hash="f" * 40)
    assert isinstance(res, CursorUnknown)
    assert res.reason in ("not_in_history", "older_than_horizon", "rebuilt")
    assert res.fallback.head_commit
    assert len(res.current_head) == 40


def test_changes_since_same_commit_returns_empty_delta(indexed_repo):
    repo, conn = indexed_repo
    last = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()["value"]
    res = changes_since(conn, repo_root=repo, last_commit_hash=last)
    assert isinstance(res, ChangesDelta)
    assert res.from_commit == last
    assert res.to_commit == last
    assert res.added_files == []
    assert res.modified_files == []
    assert res.deleted_files == []


def test_changes_since_after_commit_returns_delta(indexed_repo):
    repo, conn = indexed_repo
    cursor = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()["value"]
    # Add a file + reindex.
    (repo / "newmod.py").write_text("def fresh(): return 1\n")
    _git_commit(repo, "add newmod")
    incremental_reindex(repo_root=repo, db_path=repo / ".repolens" / "index.db")

    res = changes_since(conn, repo_root=repo, last_commit_hash=cursor)
    assert isinstance(res, ChangesDelta)
    assert "newmod.py" in res.added_files
    qnames = {s.qualified_name for s in res.added_symbols}
    assert "newmod.fresh" in qnames


def test_changes_since_returns_rich_delta_for_signature_change(
    git_python_repo: Callable[[], Path],
):
    """When a signature changes, changes_since detects it as a SignatureChange.

    (Rename detection of in-place renames is a v2 fix — see plan docs. We test
    the reliably-working signature-change path here.)
    """
    from repolens.indexer.orchestrator import full_reindex

    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    cursor_commit = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=cursor_commit)

    # Modify the signature of `authenticate`: add a keyword-only arg.
    auth_file = repo / "pkg" / "auth.py"
    auth_file.write_text(auth_file.read_text().replace(
        "def authenticate(name: str, password: str) -> bool:",
        "def authenticate(name: str, password: str, *, audit: bool = False) -> bool:",
    ))
    _git_commit(repo, "add audit kwarg")
    incremental_reindex(repo_root=repo, db_path=db)

    conn = open_store(db)
    try:
        res = changes_since(conn, repo_root=repo, last_commit_hash=cursor_commit)
        assert isinstance(res, ChangesDelta)
        sig_changes = {s.qualified_name for s in res.signature_changes}
        assert "pkg.auth.authenticate" in sig_changes, (
            f"no signature change detected; got: {sig_changes}"
        )
        change = next(
            s for s in res.signature_changes
            if s.qualified_name == "pkg.auth.authenticate"
        )
        assert change.from_signature is not None
        assert change.to_signature is not None
        assert "audit" not in (change.from_signature or "")
        assert "audit" in (change.to_signature or "")
    finally:
        conn.close()


def test_changes_since_detects_content_hash_move_as_rename(
    git_python_repo: Callable[[], Path],
):
    """A function body that moves between qnames (same content_hash) IS a rename.

    Pure in-place renames change the def line and thus the content_hash —
    those are not detected as renames in v1. Here we test the case that DOES
    work: a content-preserving move via direct snapshot manipulation.
    """
    from repolens.indexer.orchestrator import full_reindex

    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    cursor_commit = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=cursor_commit)

    # Make a no-op commit so we have two snapshots to diff against.
    (repo / "MARKER").write_text("touch\n")
    _git_commit(repo, "marker")
    incremental_reindex(repo_root=repo, db_path=db)
    new_head = head_commit_hash(repo)

    conn = open_store(db)
    try:
        target = conn.execute(
            "SELECT * FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.authenticate"),
        ).fetchone()
        assert target is not None
        conn.execute(
            "DELETE FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.authenticate"),
        )
        conn.execute(
            "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
            "signature, file_path, kind, is_public) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (new_head, "pkg.auth.check_credentials", target["content_hash"],
             target["signature"], target["file_path"], target["kind"], target["is_public"]),
        )
        conn.commit()

        res = changes_since(conn, repo_root=repo, last_commit_hash=cursor_commit)
        assert isinstance(res, ChangesDelta)
        renames = {(r.from_qualified_name, r.to_qualified_name) for r in res.renames}
        assert ("pkg.auth.authenticate", "pkg.auth.check_credentials") in renames
    finally:
        conn.close()
