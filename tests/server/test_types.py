from repolens.server.types import (
    CallSite,
    ChangesDelta,
    CursorUnknown,
    EdgeChange,
    Provenance,
    RepoOverview,
    SignatureChange,
    SymbolDetail,
    SymbolRef,
    SymbolRename,
)


def test_provenance_required_fields():
    p = Provenance(
        file="pkg/auth.py",
        byte_start=10, byte_end=120,
        line_start=2, line_end=10,
        content_hash="a" * 64,
        commit_hash="b" * 40,
    )
    assert p.file == "pkg/auth.py"
    assert p.byte_start == 10


def test_symbolref_includes_provenance():
    sr = SymbolRef(
        name="authenticate",
        qualified_name="pkg.auth.authenticate",
        kind="function",
        signature="def authenticate(name, pw) -> bool",
        is_public=True,
        resolution="full",
        provenance=Provenance(
            file="pkg/auth.py",
            byte_start=10, byte_end=200,
            line_start=2, line_end=12,
            content_hash="c" * 64,
            commit_hash="d" * 40,
        ),
    )
    assert sr.qualified_name == "pkg.auth.authenticate"
    assert sr.provenance.file == "pkg/auth.py"


def test_cursor_unknown_has_kind_and_fallback():
    cu = CursorUnknown(
        kind="cursor_unknown",
        current_head="e" * 40,
        reason="not_in_history",
        fallback=RepoOverview(
            head_commit="e" * 40,
            languages={"python": 5},
            top_packages=["pkg"],
            entry_points=["main"],
            framework_signals=[],
        ),
    )
    assert cu.kind == "cursor_unknown"
    assert cu.reason == "not_in_history"


def test_symbol_detail_summary_optional():
    """L2 isn't built yet; level=2 drill returns summary=None."""
    sd = SymbolDetail(
        symbol=SymbolRef(
            name="foo", qualified_name="m.foo", kind="function",
            signature="def foo()", is_public=True, resolution="full",
            provenance=Provenance(
                file="m.py", byte_start=0, byte_end=10,
                line_start=1, line_end=1,
                content_hash="x" * 64, commit_hash="y" * 40,
            ),
        ),
        level=2,
        summary=None,
        source=None,
    )
    assert sd.summary is None


def test_changes_delta_has_lists():
    cd = ChangesDelta(
        kind="changes",
        from_commit="a" * 40,
        to_commit="b" * 40,
        added_files=["new.py"],
        modified_files=["main.py"],
        deleted_files=["old.py"],
        added_symbols=[],
    )
    assert cd.kind == "changes"
    assert cd.added_files == ["new.py"]


def test_callsite_shape():
    cs = CallSite(
        caller=SymbolRef(
            name="login", qualified_name="m.login", kind="function",
            signature="def login()", is_public=True, resolution="full",
            provenance=Provenance(
                file="m.py", byte_start=0, byte_end=10,
                line_start=1, line_end=1,
                content_hash="x" * 64, commit_hash="y" * 40,
            ),
        ),
        callee_name="authenticate",
        callee_qualified_name="pkg.auth.authenticate",
        line=5, byte_start=42, byte_end=58,
    )
    assert cs.callee_name == "authenticate"


def test_symbol_rename_shape():
    sr = SymbolRename(
        from_qualified_name="pkg.auth.validate",
        to_qualified_name="pkg.auth.check_credentials",
        content_hash="x" * 64,
    )
    assert sr.from_qualified_name == "pkg.auth.validate"
    assert sr.to_qualified_name == "pkg.auth.check_credentials"


def test_signature_change_shape():
    sc = SignatureChange(
        qualified_name="pkg.x.foo",
        from_signature="def foo(a)",
        to_signature="def foo(a, b)",
    )
    assert sc.qualified_name == "pkg.x.foo"


def test_edge_change_shape():
    ec = EdgeChange(
        caller_qualified_name="m.f",
        callee_qualified_name="m.g",
    )
    assert ec.caller_qualified_name == "m.f"
    assert ec.callee_qualified_name == "m.g"


def test_changes_delta_rich_fields_default_to_empty():
    cd = ChangesDelta(
        from_commit="a" * 40, to_commit="b" * 40,
        added_files=[], modified_files=[], deleted_files=[],
        added_symbols=[],
    )
    assert cd.renames == []
    assert cd.signature_changes == []
    assert cd.added_edges == []
    assert cd.removed_edges == []
    assert cd.removed_symbols == []
