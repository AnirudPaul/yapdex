from repolens.server.tools.drill import drill


def test_drill_level_1_returns_metadata(indexed_repo):
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=1)
    assert detail is not None
    assert detail.level == 1
    assert detail.symbol.qualified_name == "pkg.auth.authenticate"
    assert detail.summary is None
    assert detail.source is None


def test_drill_level_2_returns_cached_summary(indexed_repo):
    """When L2 is populated, level=2 returns the summary."""
    from repolens.store.writes import upsert_semantic_cache
    repo, conn = indexed_repo

    row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=row["content_hash"],
        summary="Authenticates a user against the backend.",
        role_tags=["auth"], side_effects=["db_read"],
        confidence=0.9, generated_at=1000, generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()

    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=2)
    assert detail is not None
    assert detail.summary == "Authenticates a user against the backend."


def test_drill_level_2_missing_l2_enqueues_and_returns_none(indexed_repo):
    """L2 cache miss enqueues for the worker and returns summary=None."""
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=2)
    assert detail is not None
    assert detail.summary is None
    n = conn.execute("SELECT COUNT(*) FROM l2_queue").fetchone()[0]
    assert n >= 1


def test_drill_level_3_returns_source(indexed_repo):
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=3)
    assert detail is not None
    assert detail.level == 3
    assert detail.source is not None
    assert "def authenticate" in detail.source


def test_drill_unknown_returns_none(indexed_repo):
    repo, conn = indexed_repo
    assert drill(conn, repo_root=repo, qualified_name="nope.never", level=1) is None
