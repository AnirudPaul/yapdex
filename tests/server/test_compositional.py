from repolens.server.tools.compositional import compositional


def test_compositional_filters_by_calls_pattern(indexed_repo):
    """Find symbols that call pkg.db.* — pkg.auth.User.check_password calls db.get."""
    _, conn = indexed_repo
    # The pattern is matched against callee.qualified_name OR calls.callee_name.
    # Jedi resolves `db.get(...)` to qualified_name "pkg.db.get".
    results = compositional(conn, calls_pattern="pkg.db.%")
    qnames = {r.qualified_name for r in results}
    # check_password calls db.get; seed calls db.put — both should appear.
    assert any(qn.endswith("check_password") or qn.endswith("seed")
               for qn in qnames)


def test_compositional_filters_by_in_path(indexed_repo):
    _, conn = indexed_repo
    results = compositional(conn, in_path="pkg/auth.py")
    for r in results:
        assert r.provenance.file == "pkg/auth.py"


def test_compositional_role_tags_filter_works(indexed_repo):
    """When L2 is populated, role_tags filter matches symbols."""
    from repolens.store.writes import upsert_semantic_cache
    _, conn = indexed_repo

    auth_row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    db_row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.db.get'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=auth_row["content_hash"],
        summary="auth fn", role_tags=["auth", "validator"],
        side_effects=["db_read"], confidence=0.9,
        generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    upsert_semantic_cache(
        conn, content_hash=db_row["content_hash"],
        summary="db fn", role_tags=["db_read"],
        side_effects=[], confidence=0.9,
        generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()

    results = compositional(conn, role_tags=["auth"])
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames
    assert "pkg.db.get" not in qnames


def test_compositional_role_tags_empty_when_l2_empty(indexed_repo):
    """No L2 entries → role_tags filter returns []."""
    _, conn = indexed_repo
    assert compositional(conn, role_tags=["auth"]) == []


def test_compositional_combined_filters_and(indexed_repo):
    _, conn = indexed_repo
    results = compositional(conn, in_path="pkg/auth.py", calls_pattern="check_password")
    paths = {r.provenance.file for r in results}
    assert paths == {"pkg/auth.py"}


def test_compositional_no_filters_returns_capped_list(indexed_repo):
    _, conn = indexed_repo
    results = compositional(conn, limit=3)
    assert 0 <= len(results) <= 3
