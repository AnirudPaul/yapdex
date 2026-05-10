import subprocess
from pathlib import Path

from repolens.incremental.reindex import incremental_reindex
from repolens.server.tools.changes_since import changes_since
from repolens.server.types import ChangesDelta, CursorUnknown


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
