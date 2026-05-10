from repolens.parsers.generic_parser import parse_generic


def test_typescript_finds_function_declaration():
    src = b"export function add(a: number, b: number): number { return a + b; }\n"
    res = parse_generic("a.ts", src, language="typescript")
    names = {s.name for s in res.symbols}
    assert "add" in names


def test_go_finds_function_declaration():
    src = b'package main\n\nfunc Add(a, b int) int { return a + b }\n'
    res = parse_generic("a.go", src, language="go")
    names = {s.name for s in res.symbols}
    assert "Add" in names


def test_javascript_finds_function():
    src = b"function greet(name) { return 'hi ' + name; }\n"
    res = parse_generic("a.js", src, language="javascript")
    names = {s.name for s in res.symbols}
    assert "greet" in names


def test_no_calls_for_generic():
    src = b"function a() { b(); }\n"
    res = parse_generic("a.js", src, language="javascript")
    assert res.calls == []
