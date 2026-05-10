from repolens.semantic.cache import (
    get_cached,
    lookup_many_or_enqueue,
    lookup_or_enqueue,
)
from repolens.store.connection import open_store
from repolens.store.writes import upsert_semantic_cache


def _seed(conn, ch="a" * 64):
    upsert_semantic_cache(
        conn, content_hash=ch,
        summary="Does a thing.",
        role_tags=["auth"],
        side_effects=["db_read"],
        confidence=0.7,
        generated_at=1000,
        generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()


def test_get_cached_returns_dict(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn)
        entry = get_cached(conn, content_hash="a" * 64)
        assert entry is not None
        assert entry["summary"] == "Does a thing."
        assert entry["role_tags"] == ["auth"]
        assert entry["confidence"] == 0.7
    finally:
        conn.close()


def test_get_cached_unknown_returns_none(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        assert get_cached(conn, content_hash="z" * 64) is None
    finally:
        conn.close()


def test_lookup_or_enqueue_hit_does_not_enqueue(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn)
        entry = lookup_or_enqueue(conn, content_hash="a" * 64)
        assert entry is not None
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("a" * 64,)
        ).fetchone()[0]
        assert n == 0
    finally:
        conn.close()


def test_lookup_or_enqueue_miss_enqueues_and_returns_none(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        entry = lookup_or_enqueue(conn, content_hash="b" * 64)
        assert entry is None
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()


def test_lookup_many_or_enqueue_mixed(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn, ch="a" * 64)
        results = lookup_many_or_enqueue(conn, content_hashes=["a" * 64, "b" * 64])
        assert "a" * 64 in results and results["a" * 64]["summary"] == "Does a thing."
        assert "b" * 64 not in results
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()
