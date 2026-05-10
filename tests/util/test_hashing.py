from repolens.util.hashing import content_hash


def test_identical_input_yields_identical_hash():
    src = "def foo():\n    return 1\n"
    assert content_hash(src) == content_hash(src)


def test_trailing_whitespace_is_normalized():
    a = "def foo():   \n    return 1\n"
    b = "def foo():\n    return 1\n"
    assert content_hash(a) == content_hash(b)


def test_blank_line_runs_collapse():
    a = "def foo():\n    return 1\n\n\n\ndef bar():\n    return 2\n"
    b = "def foo():\n    return 1\n\ndef bar():\n    return 2\n"
    assert content_hash(a) == content_hash(b)


def test_semantic_change_changes_hash():
    a = "def foo():\n    return 1\n"
    b = "def foo():\n    return 2\n"
    assert content_hash(a) != content_hash(b)


def test_returns_64_hex_chars():
    h = content_hash("anything")
    assert len(h) == 64
    assert all(c in "0123456789abcdef" for c in h)
