"""End-to-end: clone fixture → git init → repolens init → query SQLite directly."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store
from repolens.store.schema import SCHEMA_VERSION


def _git_init_with_commit(target: Path) -> str:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=target, check=True, capture_output=True,
    )
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=target, check=True, capture_output=True, text=True,
    )
    return out.stdout.strip()


@pytest.mark.integration
def test_init_then_query(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny"
    shutil.copytree(tiny_repo_path, work)
    head = _git_init_with_commit(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0, result.output

    db = work / ".repolens" / "index.db"
    assert db.exists()

    conn = open_store(db)
    try:
        # 1. main.login_view exists
        row = conn.execute(
            "SELECT id, qualified_name FROM symbols WHERE qualified_name = ?",
            ("main.login_view",),
        ).fetchone()
        assert row is not None

        # 2. authenticate exists
        row2 = conn.execute(
            "SELECT id FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.authenticate",),
        ).fetchone()
        assert row2 is not None

        # 3. login_view -> authenticate edge resolved
        edge = conn.execute(
            """
            SELECT c.callee_id, s2.qualified_name AS callee_qn
            FROM calls c
            JOIN symbols s ON s.id = c.caller_id
            LEFT JOIN symbols s2 ON s2.id = c.callee_id
            WHERE s.qualified_name = ?
              AND c.callee_name = ?
            """,
            ("main.login_view", "authenticate"),
        ).fetchone()
        assert edge is not None
        assert edge["callee_id"] is not None
        assert (edge["callee_qn"] or "").endswith("authenticate")

        # 4. _hash_unused has is_public = 0
        priv = conn.execute(
            "SELECT is_public FROM symbols WHERE qualified_name = ?",
            ("pkg.auth._hash_unused",),
        ).fetchone()
        assert priv is not None
        assert priv["is_public"] == 0

        # 5. last_indexed_commit matches what git reported
        meta = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta["value"] == head
    finally:
        conn.close()


@pytest.mark.integration
def test_doctor_reports_after_init(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny2"
    shutil.copytree(tiny_repo_path, work)
    _git_init_with_commit(work)

    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work)])
    res = runner.invoke(cli, ["doctor", "--repo", str(work)])
    assert res.exit_code == 0
    assert f"schema_version: {SCHEMA_VERSION}" in res.output
    assert "files:" in res.output
    assert "symbols:" in res.output
