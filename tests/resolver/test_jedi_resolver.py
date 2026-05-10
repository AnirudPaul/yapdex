from pathlib import Path

from repolens.parsers.python_parser import parse_python
from repolens.resolver.jedi_resolver import resolve_python


def test_resolves_call_to_local_function(tiny_repo_path: Path):
    main_path = tiny_repo_path / "main.py"
    src = main_path.read_bytes()
    parsed = parse_python("main.py", src, module_dotted="main")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="main.py",
                          source=src, symbols=parsed.symbols)
    callees = {(e.caller_qname, e.callee_qname) for e in edges}
    assert any(
        c == "main.login_view" and (q or "").endswith("authenticate")
        for c, q in callees
    )


def test_resolves_method_call(tiny_repo_path: Path):
    auth_path = tiny_repo_path / "pkg" / "auth.py"
    src = auth_path.read_bytes()
    parsed = parse_python("pkg/auth.py", src, module_dotted="pkg.auth")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="pkg/auth.py",
                          source=src, symbols=parsed.symbols)
    callee_names = {e.callee_name for e in edges if e.caller_qname == "pkg.auth.authenticate"}
    assert {"User", "check_password"}.issubset(callee_names)


def test_unresolved_call_keeps_name_only(tiny_repo_path: Path):
    src = b"def foo():\n    bar_that_does_not_exist()\n"
    parsed = parse_python("z.py", src, module_dotted="z")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="z.py",
                          source=src, symbols=parsed.symbols)
    assert any(e.callee_name == "bar_that_does_not_exist" for e in edges)


def test_handles_jedi_failure_gracefully(tiny_repo_path: Path):
    src = b"def foo(:\n    pass\n"
    parsed = parse_python("z.py", src, module_dotted="z")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="z.py",
                          source=src, symbols=parsed.symbols)
    assert edges == [] or all(e.callee_qname is None for e in edges)
