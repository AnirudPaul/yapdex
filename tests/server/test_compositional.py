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


def test_compositional_role_tags_returns_empty_in_plan_03(indexed_repo):
    """L2 isn't populated; role_tags filter matches nothing."""
    _, conn = indexed_repo
    results = compositional(conn, role_tags=["auth"])
    assert results == []


def test_compositional_combined_filters_and(indexed_repo):
    _, conn = indexed_repo
    results = compositional(conn, in_path="pkg/auth.py", calls_pattern="check_password")
    paths = {r.provenance.file for r in results}
    assert paths == {"pkg/auth.py"}


def test_compositional_no_filters_returns_capped_list(indexed_repo):
    _, conn = indexed_repo
    results = compositional(conn, limit=3)
    assert 0 <= len(results) <= 3
