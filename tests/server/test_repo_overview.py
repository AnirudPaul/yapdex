from repolens.server.tools.repo_overview import repo_overview


def test_repo_overview_lists_languages_and_packages(indexed_repo):
    _, conn = indexed_repo
    ov = repo_overview(conn)
    assert "python" in ov.languages
    assert ov.languages["python"] >= 3
    assert "pkg" in ov.top_packages or "main" in ov.top_packages
    assert ov.head_commit and len(ov.head_commit) == 40


def test_repo_overview_v1_has_no_framework_signals(indexed_repo):
    _, conn = indexed_repo
    ov = repo_overview(conn)
    assert ov.framework_signals == []
