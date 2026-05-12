from click.testing import CliRunner

from yapdex import __version__
from yapdex.cli.main import cli
from yapdex.store.schema import SCHEMA_VERSION


def test_version_command_prints_versions():
    runner = CliRunner()
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0
    assert f"yapdex {__version__}" in result.output
    assert f"schema_version {SCHEMA_VERSION}" in result.output
