import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.hooks.install import HOOK_NAMES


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


def test_init_installs_hooks_by_default(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny_default_hooks"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0
    for name in HOOK_NAMES:
        assert (work / ".git" / "hooks" / name).exists()


def test_init_no_hooks_flag_skips_install(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny_skip_hooks"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work), "--no-hooks"])
    assert result.exit_code == 0
    for name in HOOK_NAMES:
        assert not (work / ".git" / "hooks" / name).exists()
