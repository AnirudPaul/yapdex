import json
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from repolens.indexer.orchestrator import full_reindex
from repolens.semantic.generator import generate_for_symbol
from repolens.semantic.ollama import OllamaError
from repolens.store.connection import open_store
from repolens.store.writes import enqueue_l2
from repolens.util.git import head_commit_hash


def _make_indexed_repo(git_python_repo) -> Path:
    repo = git_python_repo()
    full_reindex(
        repo_root=repo,
        db_path=repo / ".repolens" / "index.db",
        commit_hash=head_commit_hash(repo),
    )
    return repo


def test_generate_for_symbol_writes_cache(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"
    conn = open_store(db)
    try:
        row = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()
        ch = row["content_hash"]
        enqueue_l2(conn, content_hash=ch, enqueued_at=int(time.time()))
        conn.commit()

        client = MagicMock()
        client.generate_json.return_value = json.dumps({
            "summary": "Authenticates a user.",
            "role_tags": ["auth"],
            "side_effects": ["db_read"],
            "confidence": 0.9,
        })
        client._model = "qwen2.5:7b"

        ok = generate_for_symbol(conn, client, content_hash=ch, repo_root=repo)
        assert ok is True

        cached = conn.execute(
            "SELECT summary, confidence FROM semantic_cache WHERE content_hash=?",
            (ch,),
        ).fetchone()
        assert cached["summary"] == "Authenticates a user."
        assert cached["confidence"] == 0.9

        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", (ch,)
        ).fetchone()[0]
        assert n == 0
    finally:
        conn.close()


def test_generate_for_symbol_unknown_hash_returns_false(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        ok = generate_for_symbol(
            conn, MagicMock(), content_hash="z" * 64, repo_root=repo,
        )
        assert ok is False
    finally:
        conn.close()


def test_generate_for_symbol_propagates_ollama_error(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"
    conn = open_store(db)
    try:
        row = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()
        ch = row["content_hash"]
        client = MagicMock()
        client.generate_json.side_effect = OllamaError("boom")
        client._model = "qwen2.5:7b"

        with pytest.raises(OllamaError):
            generate_for_symbol(conn, client, content_hash=ch, repo_root=repo)
    finally:
        conn.close()
