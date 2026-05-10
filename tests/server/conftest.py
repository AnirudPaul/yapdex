"""Shared fixtures for MCP server tool tests."""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.store.writes import append_commit_history
from repolens.util.git import head_commit_hash


@pytest.fixture
def indexed_repo(
    git_python_repo: Callable[[], Path],
) -> Iterator[tuple[Path, sqlite3.Connection]]:
    """Materialize tiny_python_repo as a git repo, run full_reindex, yield (repo, conn).

    Also seeds commit_history so the initial commit is a valid cursor for
    changes_since (full_reindex does not write commit_history itself).
    """
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    commit = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=commit)
    seed_conn = open_store(db)
    try:
        with seed_conn:
            append_commit_history(seed_conn, commit_hash=commit, indexed_at=int(time.time()))
    finally:
        seed_conn.close()
    conn = open_store(db)
    try:
        yield repo, conn
    finally:
        conn.close()
