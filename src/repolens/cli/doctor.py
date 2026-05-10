"""`repolens doctor` — surface index health + recent errors."""
from __future__ import annotations

from pathlib import Path

import click

from repolens.store.connection import SchemaTooNewError, open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True)
    def doctor(repo: str) -> None:
        """Report index health and recent errors."""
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
        try:
            schema_version = conn.execute(
                "SELECT value FROM meta WHERE key='schema_version'"
            ).fetchone()["value"]
            last_commit_row = conn.execute(
                "SELECT value FROM meta WHERE key='last_indexed_commit'"
            ).fetchone()
            last_commit = last_commit_row["value"] if last_commit_row else "(none)"
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            n_errors = conn.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
            recent_errors = conn.execute(
                "SELECT file_path, error_type, message FROM errors "
                "ORDER BY occurred_at DESC LIMIT 5"
            ).fetchall()
        finally:
            conn.close()

        click.echo(f"schema_version: {schema_version}")
        click.echo(f"last_indexed_commit: {last_commit}")
        click.echo(f"files: {n_files}")
        click.echo(f"symbols: {n_symbols}")
        click.echo(f"errors_total: {n_errors}")
        if recent_errors:
            click.echo("recent errors:")
            for row in recent_errors:
                click.echo(f"  - [{row['error_type']}] {row['file_path']}: {row['message']}")
