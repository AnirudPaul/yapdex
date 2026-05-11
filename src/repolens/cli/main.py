"""click root group."""
from __future__ import annotations

import click

from repolens import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="repolens")
def cli() -> None:
    """repolens — local-first MCP code index."""


from repolens.cli.bench import register as _register_bench  # noqa: E402
from repolens.cli.doctor import register as _register_doctor  # noqa: E402
from repolens.cli.init import register as _register_init  # noqa: E402
from repolens.cli.reindex import register as _register_reindex  # noqa: E402
from repolens.cli.serve import register as _register_serve  # noqa: E402
from repolens.cli.version import register as _register_version  # noqa: E402
from repolens.cli.warm import register as _register_warm  # noqa: E402

_register_version(cli)
_register_init(cli)
_register_doctor(cli)
_register_reindex(cli)
_register_serve(cli)
_register_warm(cli)
_register_bench(cli)
