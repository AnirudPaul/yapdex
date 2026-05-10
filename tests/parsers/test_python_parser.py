from repolens.parsers.python_parser import parse_python

SAMPLE = b'''"""Auth module."""
from os import path
import sys


def authenticate(name: str, pw: str) -> bool:
    """Top-level."""
    return User(name).check(pw)


class User:
    def __init__(self, name: str) -> None:
        self.name = name

    def check(self, pw: str) -> bool:
        return False


def _private_helper() -> None:
    pass


async def fetch() -> int:
    return 0
'''


def test_finds_top_level_function():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    names = {s.name for s in res.symbols}
    assert "authenticate" in names


def test_finds_class_and_methods():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    qnames = {s.qualified_name for s in res.symbols}
    assert "pkg.auth.User" in qnames
    assert "pkg.auth.User.__init__" in qnames
    assert "pkg.auth.User.check" in qnames


def test_method_kind_is_method_not_function():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    by_qn = {s.qualified_name: s for s in res.symbols}
    assert by_qn["pkg.auth.User.check"].kind == "method"
    assert by_qn["pkg.auth.authenticate"].kind == "function"


def test_async_function_kind():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    by_qn = {s.qualified_name: s for s in res.symbols}
    assert by_qn["pkg.auth.fetch"].kind == "async_function"


def test_is_public_detection():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    by_qn = {s.qualified_name: s for s in res.symbols}
    assert by_qn["pkg.auth.authenticate"].is_public is True
    assert by_qn["pkg.auth._private_helper"].is_public is False
    assert by_qn["pkg.auth.User.__init__"].is_public is True


def test_signature_includes_def_line_no_body():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    by_qn = {s.qualified_name: s for s in res.symbols}
    sig = by_qn["pkg.auth.authenticate"].signature
    assert sig is not None
    assert "authenticate" in sig
    assert "return" not in sig


def test_imports_extracted():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    modules = {(i.module, i.imported_name) for i in res.imports}
    assert ("os", "path") in modules
    assert ("sys", None) in modules


def test_byte_ranges_are_within_source():
    res = parse_python("pkg/auth.py", SAMPLE, module_dotted="pkg.auth")
    for s in res.symbols:
        assert 0 <= s.byte_start < s.byte_end <= len(SAMPLE)


def test_malformed_source_returns_error():
    res = parse_python("bad.py", b"def : pass\n", module_dotted="bad")
    assert res.error is not None or res.symbols == []


def test_decorated_class_extracts_methods():
    src = b'''from dataclasses import dataclass


@dataclass
class Point:
    x: int
    y: int

    def shift(self, dx: int) -> "Point":
        return Point(self.x + dx, self.y)
'''
    res = parse_python("geom.py", src, module_dotted="geom")
    qnames = {s.qualified_name for s in res.symbols}
    assert "geom.Point" in qnames
    assert "geom.Point.shift" in qnames
    by_qn = {s.qualified_name: s for s in res.symbols}
    assert by_qn["geom.Point"].kind == "class"
    assert by_qn["geom.Point.shift"].kind == "method"
