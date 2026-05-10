import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli


def _git_init_repo(target: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=target, check=True, capture_output=True,
    )


def test_init_builds_index_db(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0, result.output
    assert (work / ".repolens" / "index.db").exists()
    assert "files indexed" in result.output


def test_init_errors_on_non_git_dir(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(tmp_path)])
    assert result.exit_code != 0
    assert "git" in result.output.lower()
