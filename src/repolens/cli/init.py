"""`repolens init` — build the L1 index."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.hooks.install import install_hooks
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import SchemaTooNewError, open_store
from repolens.util.git import head_commit_hash


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--no-hooks", is_flag=True, default=False,
                  help="Skip installing git hooks (post-commit/post-merge/post-checkout).")
    def init(repo: str, no_hooks: bool) -> None:
        """Build the initial L1 index for a Python repository."""
        repo_path = Path(repo).resolve()
        commit = head_commit_hash(repo_path)
        if commit is None:
            raise click.ClickException(
                f"{repo_path} is not a git repository (or has no commits)."
            )

        db_path = repo_path / ".repolens" / "index.db"
        click.echo(f"Indexing {repo_path} @ {commit[:12]}...")

        t0 = time.monotonic()
        full_reindex(repo_root=repo_path, db_path=db_path, commit_hash=commit)
        elapsed = time.monotonic() - t0

        try:
            conn = open_store(db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e
        try:
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            n_calls = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        finally:
            conn.close()

        click.echo(f"  {n_files} files indexed, {n_symbols} symbols, {n_calls} call edges")
        click.echo(f"  done in {elapsed:.1f}s -> {db_path}")

        if no_hooks:
            click.echo("  hooks: skipped (--no-hooks)")
        else:
            install_hooks(repo_path)
            click.echo("  hooks: installed (post-commit, post-merge, post-checkout)")
