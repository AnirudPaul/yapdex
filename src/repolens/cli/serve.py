"""`repolens serve` — start the MCP stdio server (with optional L2 worker)."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import click

from repolens.constants import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL
from repolens.semantic.ollama import OllamaClient
from repolens.semantic.worker import L2Worker
from repolens.server.app import build_server
from repolens.store.connection import SchemaTooNewError, open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--no-l2", is_flag=True, default=False,
                  help="Disable the L2 worker even if Ollama is available.")
    def serve(repo: str, no_l2: bool) -> None:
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

        stop_event = threading.Event()
        worker: L2Worker | None = None
        if not no_l2:
            client = OllamaClient(
                base_url=DEFAULT_OLLAMA_URL, model=DEFAULT_OLLAMA_MODEL,
            )
            if client.is_available():
                worker = L2Worker(
                    db_path=db_path, repo_root=repo_path,
                    ollama_client=client, stop_event=stop_event,
                )
                worker.start()
            else:
                # Stderr only — stdout is the MCP transport.
                print(
                    f"repolens: Ollama not reachable at {DEFAULT_OLLAMA_URL} "
                    f"or model {DEFAULT_OLLAMA_MODEL} not loaded; L2 disabled.",
                    file=sys.stderr,
                )

        server = build_server(conn=conn, repo_root=repo_path)
        try:
            server.run(transport="stdio")
        finally:
            stop_event.set()
            if worker is not None:
                worker.join(timeout=2.0)
            conn.close()
