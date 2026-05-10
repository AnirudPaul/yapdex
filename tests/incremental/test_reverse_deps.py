from collections.abc import Callable
from pathlib import Path

from repolens.incremental.reverse_deps import compute_reverse_deps
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def test_reverse_deps_finds_caller(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        deps = compute_reverse_deps(conn, changed_files={"pkg/auth.py"})
        # main.py calls into pkg/auth.py via login_view -> authenticate.
        assert "main.py" in deps
        # The originally-changed file is also returned.
        assert "pkg/auth.py" in deps
    finally:
        conn.close()


def test_reverse_deps_handles_no_callers(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        deps = compute_reverse_deps(conn, changed_files={"main.py"})
        # Nothing imports main.py — closure is just self.
        assert deps == {"main.py"}
    finally:
        conn.close()


def test_reverse_deps_unknown_file_returns_only_self(
    git_python_repo: Callable[[], Path],
):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        deps = compute_reverse_deps(conn, changed_files={"never_indexed.py"})
        assert deps == {"never_indexed.py"}
    finally:
        conn.close()
