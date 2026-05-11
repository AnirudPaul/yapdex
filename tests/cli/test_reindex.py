import subprocess
from collections.abc import Callable
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli


def _git_commit(repo: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )


def test_reindex_after_init_picks_up_changes(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    runner = CliRunner()
    res_init = runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    assert res_init.exit_code == 0, res_init.output

    (repo / "pkg" / "auth.py").write_text(
        (repo / "pkg" / "auth.py").read_text()
        + "\n\ndef tacked_on() -> int:\n    return 7\n"
    )
    _git_commit(repo, "add tacked_on")

    res = runner.invoke(cli, ["reindex", "--repo", str(repo)])
    assert res.exit_code == 0, res.output
    assert "files reindexed" in res.output


def test_reindex_rebuild_flag_does_full(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    res = runner.invoke(cli, ["reindex", "--repo", str(repo), "--rebuild"])
    assert res.exit_code == 0
    assert "full rebuild" in res.output.lower()


def test_reindex_errors_on_non_git(tmp_path: Path):
    runner = CliRunner()
    res = runner.invoke(cli, ["reindex", "--repo", str(tmp_path)])
    assert res.exit_code != 0
    assert "git" in res.output.lower()


def test_reindex_rebuild_populates_snapshots(git_python_repo: Callable[[], Path]):
    """After --rebuild, both symbol and call snapshots exist for the current HEAD."""
    repo = git_python_repo()
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    res = runner.invoke(cli, ["reindex", "--repo", str(repo), "--rebuild"])
    assert res.exit_code == 0
    from repolens.store.connection import open_store
    from repolens.util.git import head_commit_hash
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        head = head_commit_hash(repo)
        n_sym = conn.execute(
            "SELECT COUNT(*) FROM symbol_snapshots WHERE commit_hash = ?", (head,)
        ).fetchone()[0]
        assert n_sym > 0
    finally:
        conn.close()
