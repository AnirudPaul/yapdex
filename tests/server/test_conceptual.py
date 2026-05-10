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
