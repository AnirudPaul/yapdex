from click.testing import CliRunner

from repolens.cli.main import cli


def test_serve_help_shows_command():
    runner = CliRunner()
    res = runner.invoke(cli, ["serve", "--help"])
    assert res.exit_code == 0
    assert "Start the MCP" in res.output or "stdio" in res.output


def test_serve_errors_on_missing_index(tmp_path):
    runner = CliRunner()
    res = runner.invoke(cli, ["serve", "--repo", str(tmp_path)])
    assert res.exit_code != 0
    assert "index" in res.output.lower() or "init" in res.output.lower()
