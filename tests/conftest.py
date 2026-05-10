"""Shared pytest fixtures."""
from __future__ import annotations

import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"
TINY_REPO = FIXTURES_DIR / "tiny_python_repo"


@pytest.fixture
def tiny_repo_path() -> Path:
    """Filesystem path to the bundled tiny_python_repo fixture."""
    assert TINY_REPO.exists(), f"fixture missing: {TINY_REPO}"
    return TINY_REPO


@pytest.fixture
def memory_db() -> sqlite3.Connection:
    """An empty in-memory SQLite connection for store unit tests."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def tmp_db_path(tmp_path: Path) -> Path:
    """A path where a test can create a fresh on-disk SQLite db."""
    return tmp_path / "test_index.db"


def _git(target: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=target, check=check, capture_output=True, text=True,
    )


@pytest.fixture
def git_python_repo(tmp_path: Path) -> Callable[[], Path]:
    """Factory that materializes the tiny_python_repo fixture as a real git repo.

    Returns a callable; calling it copies the bundled tree into a fresh
    tmp_path subdir, runs `git init -b main`, makes one commit, and returns
    the repo path. Use it as:

        repo = git_python_repo()
        # repo now has tiny_python_repo files + one commit on main
    """
    def _factory() -> Path:
        idx = len([p for p in tmp_path.iterdir() if p.is_dir()])
        work = tmp_path / f"repo_{idx}"
        shutil.copytree(TINY_REPO, work)
        _git(work, "init", "-b", "main")
        _git(work, "add", "-A")
        _git(work, "commit", "-m", "init")
        return work
    return _factory
