"""`repolens serve` — start the MCP stdio server."""
from __future__ import annotations

from pathlib import Path

import click

from repolens.server.app import build_server
from repolens.store.connection import SchemaTooNewError, open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    def serve(repo: str) -> None:
        """Start the MCP stdio server for the indexed repository."""
        repo_path = Path(repo).resolve()
        db_path = repo_path / ".repolens" / "index.db"
        if not db_path.exists():
            raise click.ClickException(
                f"no index at {db_path} — run 'repolens init' first."
            )
        try:
            conn = open_store(db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e

        server = build_server(conn=conn, repo_root=repo_path)
        # FastMCP.run blocks on stdio until the client disconnects.
        server.run(transport="stdio")
