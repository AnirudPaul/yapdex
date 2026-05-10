from repolens.server.tools.pinpoint import pinpoint


def test_pinpoint_finds_top_level_function(indexed_repo):
    _, conn = indexed_repo
    results = pinpoint(conn, name="authenticate")
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames


def test_pinpoint_can_filter_by_kind(indexed_repo):
    _, conn = indexed_repo
    classes = pinpoint(conn, name="User", kind="class")
    assert all(r.kind == "class" for r in classes)
    assert any(r.qualified_name == "pkg.auth.User" for r in classes)


def test_pinpoint_can_filter_by_file(indexed_repo):
    _, conn = indexed_repo
    results = pinpoint(conn, name="authenticate", in_file="pkg/auth.py")
    assert len(results) == 1
    assert results[0].provenance.file == "pkg/auth.py"


def test_pinpoint_unknown_returns_empty(indexed_repo):
    _, conn = indexed_repo
    results = pinpoint(conn, name="totally_made_up")
    assert results == []


def test_pinpoint_results_carry_provenance(indexed_repo):
    _, conn = indexed_repo
    results = pinpoint(conn, name="authenticate")
    for r in results:
        assert r.provenance.file
        assert r.provenance.byte_end > r.provenance.byte_start
        assert len(r.provenance.content_hash) == 64
        assert len(r.provenance.commit_hash) == 40
