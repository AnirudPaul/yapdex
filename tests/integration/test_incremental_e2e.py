"""End-to-end: init → modify → commit → reindex → assert index updated."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )


@pytest.mark.integration
def test_incremental_picks_up_new_function(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "incr"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")

    runner = CliRunner()
    res = runner.invoke(cli, ["init", "--repo", str(work)])
    assert res.exit_code == 0, res.output

    auth = work / "pkg" / "auth.py"
    auth.write_text(auth.read_text() + "\n\ndef shiny() -> int:\n    return 1\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "add shiny")

    res2 = runner.invoke(cli, ["reindex", "--repo", str(work)])
    assert res2.exit_code == 0, res2.output

    conn = open_store(work / ".repolens" / "index.db")
    try:
        row = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.shiny",),
        ).fetchone()
        assert row is not None, "new symbol not picked up by incremental reindex"
        n_hist = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n_hist >= 1
    finally:
        conn.close()


@pytest.mark.integration
def test_incremental_handles_rename(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "incr_rename"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")

    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work)])

    (work / "pkg" / "db.py").rename(work / "pkg" / "store.py")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "rename db -> store")

    runner.invoke(cli, ["reindex", "--repo", str(work)])

    conn = open_store(work / ".repolens" / "index.db")
    try:
        old = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.db.%'"
        ).fetchall()
        assert old == []
        new = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.store.%'"
        ).fetchall()
        assert new
    finally:
        conn.close()
