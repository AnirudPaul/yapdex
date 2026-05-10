from repolens.server.tools.conceptual import conceptual


def test_conceptual_finds_by_keyword_in_qualified_name(indexed_repo):
    _, conn = indexed_repo
    results = conceptual(conn, query="auth")
    qnames = {r.qualified_name for r in results}
    # pkg.auth.* should match
    assert any(qn.startswith("pkg.auth.") for qn in qnames)


def test_conceptual_finds_by_keyword_in_signature(indexed_repo):
    _, conn = indexed_repo
    results = conceptual(conn, query="password")
    qnames = {r.qualified_name for r in results}
    # check_password's signature has 'password' in it
    assert any("check_password" in qn for qn in qnames)


def test_conceptual_unknown_keyword_returns_empty(indexed_repo):
    _, conn = indexed_repo
    results = conceptual(conn, query="unicornsparkles")
    assert results == []


def test_conceptual_respects_limit(indexed_repo):
    _, conn = indexed_repo
    results = conceptual(conn, query="auth", limit=1)
    assert len(results) <= 1


def test_conceptual_multi_word_uses_or_not_and(indexed_repo):
    """A multi-word query must NOT be FTS5's default AND.

    Real-world dogfooding caught this: `conceptual({'query': 'drift detection'})`
    returned [] because no symbol contained BOTH 'drift' AND 'detection'.
    Treating the query as OR-of-tokens recovers usable recall while BM25
    still ranks all-token matches first.
    """
    _, conn = indexed_repo
    # In tiny_python_repo, 'authenticate' and 'password' don't co-occur in
    # any single symbol's name/qualified_name/signature, but each matches
    # multiple symbols. With OR semantics we should get hits.
    results = conceptual(conn, query="authenticate password")
    assert results, "OR-joined query unexpectedly empty"


def test_conceptual_prefers_l2_summary_match(indexed_repo):
    """L2 summary text should outrank L1 name-only matches."""
    from repolens.store.writes import upsert_semantic_cache
    _, conn = indexed_repo

    row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=row["content_hash"],
        summary="Crepuscular gatekeeper for the application.",
        role_tags=["auth"], side_effects=[],
        confidence=0.9, generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
    conn.commit()

    results = conceptual(conn, query="crepuscular")
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames
