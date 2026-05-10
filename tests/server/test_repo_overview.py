from repolens.server.tools.repo_overview import repo_overview


def test_repo_overview_lists_languages_and_packages(indexed_repo):
    _, conn = indexed_repo
    ov = repo_overview(conn)
    assert "python" in ov.languages
    assert ov.languages["python"] >= 3
    assert "pkg" in ov.top_packages or "main" in ov.top_packages
    assert ov.head_commit and len(ov.head_commit) == 40


def test_repo_overview_framework_signals_derived_from_role_tags(indexed_repo):
    """When L2 has http_handler / route_handler tags, framework signals appear."""
    from repolens.store.writes import upsert_semantic_cache
    _, conn = indexed_repo
    rows = conn.execute("SELECT content_hash FROM symbols LIMIT 3").fetchall()
    for r in rows:
        upsert_semantic_cache(
            conn, content_hash=r["content_hash"],
            summary="x", role_tags=["http_handler", "route_handler"],
            side_effects=[], confidence=0.9,
            generated_at=1, generator_model="ollama:qwen2.5:7b",
        )
    conn.commit()
    ov = repo_overview(conn)
    assert "http_handler" in ov.framework_signals or "route_handler" in ov.framework_signals


def test_repo_overview_framework_signals_empty_when_l2_empty(indexed_repo):
    _, conn = indexed_repo
    ov = repo_overview(conn)
    assert ov.framework_signals == []
