"""`yapdex version` — print version info."""
from __future__ import annotations

import click

from yapdex import __version__
from yapdex.store.schema import SCHEMA_VERSION


def register(group: click.Group) -> None:
    @group.command()
    def version() -> None:
        """Print yapdex version + schema version."""
        click.echo(f"yapdex {__version__}")
        click.echo(f"schema_version {SCHEMA_VERSION}")
