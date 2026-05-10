"""Shared pytest fixtures."""
from __future__ import annotations

import sqlite3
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
