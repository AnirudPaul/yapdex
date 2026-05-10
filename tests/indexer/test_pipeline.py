from pathlib import Path

from repolens.indexer.pipeline import index_one_file


def test_python_pipeline_emits_symbols_and_calls(tiny_repo_path: Path):
    result = index_one_file(
        repo_root=tiny_repo_path,
        abs_path=tiny_repo_path / "main.py",
        language="python",
    )
    assert result.error is None
    qnames = {s.qualified_name for s in result.symbols}
    assert "main.login_view" in qnames
    assert any(c.caller_qname == "main.login_view" for c in result.calls)


def test_python_pipeline_emits_imports(tiny_repo_path: Path):
    result = index_one_file(
        repo_root=tiny_repo_path,
        abs_path=tiny_repo_path / "main.py",
        language="python",
    )
    modules = {i.module for i in result.imports}
    assert "pkg.auth" in modules or "pkg" in modules


def test_pipeline_handles_unreadable_file(tmp_path: Path):
    p = tmp_path / "ghost.py"  # never created
    result = index_one_file(repo_root=tmp_path, abs_path=p, language="python")
    assert result.error is not None
    assert result.symbols == []


def test_generic_pipeline_no_calls(tmp_path: Path):
    p = tmp_path / "a.ts"
    p.write_text("function a() { b(); }\n")
    result = index_one_file(repo_root=tmp_path, abs_path=p, language="typescript")
    assert result.error is None
    assert result.calls == []
    names = {s.name for s in result.symbols}
    assert "a" in names
