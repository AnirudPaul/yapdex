import subprocess
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.drift import is_drifted
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def test_no_drift_after_clean_index(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    conn = open_store(db)
    try:
        assert is_drifted(conn, repo_root=repo, last_indexed=head, head=head) is False
    finally:
        conn.close()


def test_drift_when_content_hash_mismatches(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    # Mutate an indexed file's bytes WITHOUT changing the index — this simulates
    # a divergent state (e.g. user did `git reset --hard <other-branch>`).
    (repo / "main.py").write_text("# wholly different content\nx = 1\n")

    conn = open_store(db)
    try:
        # Pretend the index thinks it's at HEAD but the working tree doesn't match.
        assert is_drifted(
            conn, repo_root=repo, last_indexed=head, head=head, sample_size=5
        ) is True
    finally:
        conn.close()


def test_drift_when_last_indexed_commit_unknown(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    conn = open_store(db)
    try:
        ghost = "f" * 40
        assert is_drifted(conn, repo_root=repo, last_indexed=ghost, head=head) is True
    finally:
        conn.close()


def test_drift_when_jump_exceeds_horizon(git_python_repo: Callable[[], Path]):
    """A commit jump far past the configured horizon triggers drift."""
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    for i in range(12):
        (repo / "main.py").write_text(f"# tick {i}\n")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", f"t{i}"],
            cwd=repo, check=True, capture_output=True,
        )
    new_head = head_commit_hash(repo)

    conn = open_store(db)
    try:
        # last_indexed is 12 commits ago; HEAD jumped past horizon=10.
        assert is_drifted(
            conn, repo_root=repo, last_indexed=head, head=new_head, jump_horizon=10
        ) is True
    finally:
        conn.close()
