"""Shared fixtures for MCP server tool tests."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


@pytest.fixture
def indexed_repo(
    git_python_repo: Callable[[], Path],
) -> Iterator[tuple[Path, sqlite3.Connection]]:
    """Materialize tiny_python_repo as a git repo, run full_reindex, yield (repo, conn)."""
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))
    conn = open_store(db)
    try:
        yield repo, conn
    finally:
        conn.close()
