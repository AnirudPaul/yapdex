"""Tests for the callers tool."""
from repolens.server.tools.callers import callers


def test_callers_finds_direct_caller(indexed_repo):
    _, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate")
    qnames = {s.caller.qualified_name for s in sites}
    # main.login_view calls authenticate.
    assert "main.login_view" in qnames


def test_callers_includes_call_site_metadata(indexed_repo):
    _, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate")
    for s in sites:
        assert s.callee_name == "authenticate"
        assert s.byte_end > s.byte_start
        assert s.line >= 1


def test_callers_unknown_returns_empty(indexed_repo):
    _, conn = indexed_repo
    assert callers(conn, qualified_name="nope.does_not_exist") == []


def test_callers_transitive_chains(indexed_repo):
    """check_password is called by authenticate, which is called by login_view.
    Transitive callers must include both authenticate AND login_view."""
    _, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.User.check_password", transitive=True)
    qnames = {s.caller.qualified_name for s in sites}
    assert "pkg.auth.authenticate" in qnames
    assert "main.login_view" in qnames


def test_callers_respects_limit(indexed_repo):
    _, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate", limit=1)
    assert len(sites) <= 1
