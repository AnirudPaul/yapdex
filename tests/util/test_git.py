import subprocess
from pathlib import Path

import pytest

from repolens.util.git import head_commit_hash


@pytest.fixture
def tmp_git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit",
         "--allow-empty", "-m", "init"],
        cwd=tmp_path, check=True, capture_output=True,
    )
    return tmp_path


def test_head_commit_hash_returns_40_hex(tmp_git_repo: Path):
    h = head_commit_hash(tmp_git_repo)
    assert len(h) == 40
    assert all(c in "0123456789abcdef" for c in h)


def test_head_commit_hash_returns_none_for_non_repo(tmp_path: Path):
    assert head_commit_hash(tmp_path) is None
