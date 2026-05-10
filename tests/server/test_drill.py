from repolens.server.tools.drill import drill


def test_drill_level_1_returns_metadata(indexed_repo):
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=1)
    assert detail is not None
    assert detail.level == 1
    assert detail.symbol.qualified_name == "pkg.auth.authenticate"
    assert detail.summary is None
    assert detail.source is None


def test_drill_level_2_summary_is_none_until_plan_04(indexed_repo):
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=2)
    assert detail is not None
    assert detail.level == 2
    assert detail.summary is None
    assert detail.source is None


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
