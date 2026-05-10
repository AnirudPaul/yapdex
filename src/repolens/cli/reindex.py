"""`repolens reindex` — incremental or full reindex."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.incremental.reindex import incremental_reindex
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import SchemaTooNewError
from repolens.util.git import head_commit_hash


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--rebuild", is_flag=True, default=False,
                  help="Force a full rebuild instead of an incremental update.")
    @click.option("--include-dirty", is_flag=True, default=False,
                  help="(reserved; not yet implemented in v1) include uncommitted changes.")
    def reindex(repo: str, rebuild: bool, include_dirty: bool) -> None:
        """Update the index incrementally (or fully with --rebuild)."""
        repo_path = Path(repo).resolve()
        commit = head_commit_hash(repo_path)
        if commit is None:
            raise click.ClickException(
                f"{repo_path} is not a git repository (or has no commits)."
            )
        db_path = repo_path / ".repolens" / "index.db"

        if include_dirty:
            click.echo("note: --include-dirty is reserved for a future release; ignored.")

        if rebuild:
            t0 = time.monotonic()
            full_reindex(repo_root=repo_path, db_path=db_path, commit_hash=commit)
            click.echo(f"full rebuild: done in {time.monotonic() - t0:.1f}s")
            return

        try:
            result = incremental_reindex(repo_root=repo_path, db_path=db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e

        if result.full_rebuild:
            click.echo(
                f"full rebuild (drift or first run): done in {result.elapsed_seconds:.1f}s"
            )
        else:
            click.echo(
                f"incremental: {len(result.reindexed_files)} files reindexed, "
                f"{len(result.deleted_files)} dropped, in {result.elapsed_seconds:.2f}s"
            )
