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
