"""Background daemon thread that drains the L2 queue."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from repolens.semantic.generator import generate_for_symbol
from repolens.semantic.ollama import OllamaClient, OllamaError
from repolens.store.connection import open_store
from repolens.store.writes import dequeue_l2, mark_l2_failed

_log = logging.getLogger(__name__)


class L2Worker(threading.Thread):
    """Drains the l2_queue table, generating one cache entry per iteration.

    Runs as a daemon thread so process exit terminates it. Use `stop_event` to
    signal a graceful shutdown.
    """

    def __init__(
        self,
        *,
        db_path: Path,
        repo_root: Path,
        ollama_client: OllamaClient,
        stop_event: threading.Event,
        idle_sleep_seconds: float = 0.5,
    ) -> None:
        super().__init__(daemon=True, name="repolens-l2-worker")
        self._db_path = db_path
        self._repo_root = repo_root
        self._client = ollama_client
        self._stop_event = stop_event
        self._idle_sleep = idle_sleep_seconds

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._tick()
            except Exception as e:
                _log.exception("L2 worker iteration crashed: %s", e)
            self._stop_event.wait(timeout=self._idle_sleep)

    def _tick(self) -> None:
        conn = open_store(self._db_path)
        try:
            content_hash = dequeue_l2(conn)
            if content_hash is None:
                return
            try:
                generate_for_symbol(
                    conn, self._client,
                    content_hash=content_hash, repo_root=self._repo_root,
                )
            except OllamaError as e:
                mark_l2_failed(conn, content_hash=content_hash, error=str(e)[:500])
                conn.commit()
            except ValueError as e:
                mark_l2_failed(conn, content_hash=content_hash, error=str(e)[:500])
                conn.commit()
        finally:
            conn.close()
