from click.testing import CliRunner

from repolens.cli.main import cli


def test_bench_help_lists_options():
    runner = CliRunner()
    res = runner.invoke(cli, ["bench", "--help"])
    assert res.exit_code == 0
    assert "--runners" in res.output
    assert "--out-dir" in res.output


def test_bench_errors_with_no_runners_selected():
    runner = CliRunner()
    res = runner.invoke(cli, ["bench", "--runners", ""])
    assert res.exit_code != 0
