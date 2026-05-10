import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store


def _make_indexed(tiny_repo_path: Path, work: Path) -> None:
    shutil.copytree(tiny_repo_path, work)
    subprocess.run(["git", "init", "-b", "main"], cwd=work, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=work, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=work, check=True, capture_output=True,
    )
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work), "--no-hooks"])


def test_warm_enqueues_all_public_symbols(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "warm"
    _make_indexed(tiny_repo_path, work)

    runner = CliRunner()
    res = runner.invoke(cli, ["warm", "--repo", str(work)])
    assert res.exit_code == 0, res.output
    assert "enqueued" in res.output.lower()

    conn = open_store(work / ".repolens" / "index.db")
    try:
        n = conn.execute("SELECT COUNT(*) FROM l2_queue").fetchone()[0]
        assert n > 0
    finally:
        conn.close()


def test_warm_errors_on_missing_index(tmp_path: Path):
    runner = CliRunner()
    res = runner.invoke(cli, ["warm", "--repo", str(tmp_path)])
    assert res.exit_code != 0
