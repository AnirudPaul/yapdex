import subprocess
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.reindex import IncrementalResult, incremental_reindex
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def _git_commit(repo: Path, msg: str) -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )
    return head_commit_hash(repo)


def _full_reindex(repo: Path) -> Path:
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))
    return db


def test_incremental_picks_up_modified_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    p = repo / "pkg" / "auth.py"
    p.write_text(p.read_text() + "\n\ndef brand_new() -> int:\n    return 42\n")
    new_head = _git_commit(repo, "add brand_new")

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert isinstance(res, IncrementalResult)
    assert res.full_rebuild is False
    assert "pkg/auth.py" in res.reindexed_files

    conn = open_store(db)
    try:
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.brand_new",),
        ).fetchall()
        assert len(rows) == 1
        meta_v = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta_v["value"] == new_head
        n_hist = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n_hist >= 1
    finally:
        conn.close()


def test_incremental_handles_deleted_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    (repo / "pkg" / "db.py").unlink()
    _git_commit(repo, "delete db")

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is False
    assert "pkg/db.py" in res.deleted_files

    conn = open_store(db)
    try:
        rows = conn.execute(
            "SELECT path FROM files WHERE path = 'pkg/db.py'"
        ).fetchall()
        assert rows == []
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.db.%'"
        ).fetchall()
        assert rows == []
    finally:
        conn.close()


def test_incremental_falls_back_to_full_on_drift(
    git_python_repo: Callable[[], Path],
):
    repo = git_python_repo()
    db = _full_reindex(repo)

    # Corrupt last_indexed_commit so drift detection trips.
    conn = open_store(db)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='last_indexed_commit'",
        ("f" * 40,),
    )
    conn.commit()
    conn.close()

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is True

    conn = open_store(db)
    try:
        meta_v = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta_v["value"] == head_commit_hash(repo)
    finally:
        conn.close()


def test_incremental_no_op_when_already_at_head(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is False
    assert res.reindexed_files == set()
    assert res.deleted_files == set()


def test_incremental_reindex_writes_snapshots(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    (repo / "pkg" / "auth.py").write_text(
        (repo / "pkg" / "auth.py").read_text()
        + "\n\ndef snapped() -> int:\n    return 7\n"
    )
    new_head = _git_commit(repo, "add snapped")

    incremental_reindex(repo_root=repo, db_path=db)

    conn = open_store(db)
    try:
        row = conn.execute(
            "SELECT 1 FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.snapped"),
        ).fetchone()
        assert row is not None
    finally:
        conn.close()
