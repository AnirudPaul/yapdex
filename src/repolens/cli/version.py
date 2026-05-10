"""`repolens version` — print version info."""
from __future__ import annotations

import click

from repolens import __version__
from repolens.store.schema import SCHEMA_VERSION


def register(group: click.Group) -> None:
    @group.command()
    def version() -> None:
        """Print repolens version + schema version."""
        click.echo(f"repolens {__version__}")
        click.echo(f"schema_version {SCHEMA_VERSION}")
