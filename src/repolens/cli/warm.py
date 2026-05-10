"""`repolens warm` — eagerly enqueue every public symbol for L2 generation."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.store.connection import SchemaTooNewError, open_store
from repolens.store.writes import enqueue_l2


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--include-private", is_flag=True, default=False,
                  help="Also enqueue symbols where is_public=0 (default: public only).")
    def warm(repo: str, include_private: bool) -> None:
        """Enqueue all symbols for L2 generation. Run while `repolens serve` runs."""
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
            sql = "SELECT DISTINCT content_hash FROM symbols"
            if not include_private:
                sql += " WHERE is_public = 1"
            now = int(time.time())
            count = 0
            with conn:
                for row in conn.execute(sql):
                    enqueue_l2(conn, content_hash=row["content_hash"], enqueued_at=now)
                    count += 1
        finally:
            conn.close()

        click.echo(f"enqueued {count} symbols for L2 generation. "
                   f"Run 'repolens serve' (or it's already running) to drain the queue.")
