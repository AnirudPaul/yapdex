from click.testing import CliRunner

from repolens import __version__
from repolens.cli.main import cli
from repolens.store.schema import SCHEMA_VERSION


def test_version_command_prints_versions():
    runner = CliRunner()
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0
    assert f"repolens {__version__}" in result.output
    assert f"schema_version {SCHEMA_VERSION}" in result.output
