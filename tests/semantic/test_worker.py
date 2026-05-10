import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

from repolens.indexer.orchestrator import full_reindex
from repolens.semantic.worker import L2Worker
from repolens.store.connection import open_store
from repolens.store.writes import enqueue_l2
from repolens.util.git import head_commit_hash


def _seed_indexed_repo(git_python_repo) -> tuple[Path, str]:
    repo = git_python_repo()
    full_reindex(
        repo_root=repo,
        db_path=repo / ".repolens" / "index.db",
        commit_hash=head_commit_hash(repo),
    )
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        ch = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()["content_hash"]
        enqueue_l2(conn, content_hash=ch, enqueued_at=int(time.time()))
        conn.commit()
    finally:
        conn.close()
    return repo, ch


def test_worker_drains_one_pending_entry(git_python_repo):
    repo, ch = _seed_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"

    client = MagicMock()
    client.generate_json.return_value = json.dumps({
        "summary": "X.", "role_tags": ["auth"], "side_effects": [], "confidence": 0.5,
    })
    client._model = "qwen2.5:7b"

    stop = threading.Event()
    worker = L2Worker(
        db_path=db, repo_root=repo, ollama_client=client,
        stop_event=stop, idle_sleep_seconds=0.05,
    )
    worker.start()
    deadline = time.monotonic() + 5.0
    row = None
    while time.monotonic() < deadline:
        conn = open_store(db)
        try:
            row = conn.execute(
                "SELECT 1 FROM semantic_cache WHERE content_hash=?", (ch,)
            ).fetchone()
        finally:
            conn.close()
        if row:
            break
        time.sleep(0.1)
    stop.set()
    worker.join(timeout=2.0)

    assert row is not None, "worker did not populate the cache in time"


def test_worker_marks_failure_on_ollama_error(git_python_repo):
    from repolens.semantic.ollama import OllamaError

    repo, ch = _seed_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"

    client = MagicMock()
    client.generate_json.side_effect = OllamaError("boom")
    client._model = "qwen2.5:7b"

    stop = threading.Event()
    worker = L2Worker(
        db_path=db, repo_root=repo, ollama_client=client,
        stop_event=stop, idle_sleep_seconds=0.05,
    )
    worker.start()
    deadline = time.monotonic() + 5.0
    row = None
    while time.monotonic() < deadline:
        conn = open_store(db)
        try:
            row = conn.execute(
                "SELECT attempts FROM l2_queue WHERE content_hash=?", (ch,)
            ).fetchone()
        finally:
            conn.close()
        if row and row["attempts"] > 0:
            break
        time.sleep(0.1)
    stop.set()
    worker.join(timeout=2.0)

    assert row is not None and row["attempts"] >= 1
