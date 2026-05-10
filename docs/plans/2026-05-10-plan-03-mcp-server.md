# repolens — Plan 03: MCP Server + 7 Tools

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a stdio MCP server that exposes the seven tools defined in the spec — `pinpoint`, `callers`, `compositional`, `conceptual`, `changes_since`, `drill`, `repo_overview` — backed by the L1 SQLite index built in Plans 01–02. Tools that the spec describes as L1+L2 ship a structural-only v1 that becomes richer once Plan 04 populates the L2 cache.

**Architecture:** A new `server/` package wraps a `FastMCP` instance and registers each tool. Each tool is implemented as a plain Python function that takes pydantic-validated input + a `sqlite3.Connection` and returns a pydantic model — making them unit-testable without spinning up the MCP transport. The CLI gains `repolens serve` for stdio. Schema bumps to v3 to add a `symbols_fts` virtual table backing `conceptual` (FTS5 over L1 signatures + qualified names; Plan 04 will add a richer L2-backed `semantic_cache_fts` and switch `conceptual` to prefer it).

**Tech Stack:** Python 3.11+, the `mcp` Python SDK (`FastMCP`), pydantic v2, SQLite FTS5 (built-in), pytest.

**Plan-03 scope ↔ Plan-04 hand-off (read this before implementing):**

| Tool | Plan 03 (this plan) | Plan 04 enhancement |
|---|---|---|
| `pinpoint` | full L1 lookup | unchanged |
| `callers` | full L1 (1-hop + transitive via recursive CTE) | unchanged |
| `compositional` | `calls_pattern` + `in_path` filters; `role_tags` arg accepted but matches nothing (L2 empty) | L2 role_tags become real |
| `conceptual` | FTS5 over `name`/`qualified_name`/`signature` (L1 fallback) | preferred path: FTS5 over L2 summaries |
| `changes_since` | **file-level** delta: A/M/D/R + currently-indexed symbols for A/M files; CursorUnknown protocol works | full structural delta with rename/signature-change tracking |
| `drill` | `level=1` (L1 metadata), `level=3` (raw source) | `level=2` returns L2 summary |
| `repo_overview` | structural: file tree, top-level public symbols, language counts | LLM-generated tagline + framework signals |

This plan does NOT call any LLM, does NOT install Ollama, does NOT touch L2 storage.

---

## File Structure (created or modified by this plan)

```
src/repolens/
├── store/
│   ├── schema.py                  [MODIFIED] bump to v3; add symbols_fts virtual table
│   └── connection.py              [MODIFIED] register v2→v3 migration
├── server/                        [NEW]
│   ├── __init__.py
│   ├── types.py                   pydantic models for tool I/O
│   ├── app.py                     FastMCP instance + tool registrations
│   └── tools/
│       ├── __init__.py
│       ├── pinpoint.py
│       ├── callers.py
│       ├── compositional.py
│       ├── conceptual.py
│       ├── changes_since.py
│       ├── drill.py
│       └── repo_overview.py
└── cli/
    ├── serve.py                   [NEW] `repolens serve` command
    └── main.py                    [MODIFIED] register serve

tests/
├── server/                        [NEW]
│   ├── __init__.py
│   ├── conftest.py                fixture: opened L1 DB on tiny_python_repo
│   └── test_<each_tool>.py        one test file per tool
├── cli/
│   └── test_serve.py              [NEW] smoke test for CLI start
├── store/
│   ├── test_schema.py             [MODIFIED] assert symbols_fts exists
│   └── test_connection.py         [MODIFIED] migration v2→v3 test
└── integration/
    └── test_mcp_server_e2e.py     [NEW] subprocess-launched MCP server, real protocol
```

**Total task count:** 14.

---

## Task 1: Add `mcp` dependency + smoke import

**Files:**
- Modify: `pyproject.toml`

The `mcp` Python SDK provides `FastMCP` for ergonomic server definition.

- [ ] **Step 1.1: Add `mcp` to dependencies**

In `pyproject.toml`, find the `dependencies = [...]` block and add `"mcp>=1.2"` to the list (alphabetical order is fine — keep it readable):

```toml
dependencies = [
    "click>=8.1",
    "jedi>=0.19",
    "mcp>=1.2",
    "pathspec>=0.12",
    "tree-sitter>=0.25",
    "tree-sitter-go>=0.25",
    "tree-sitter-java>=0.23",
    "tree-sitter-javascript>=0.25",
    "tree-sitter-python>=0.25",
    "tree-sitter-rust>=0.24",
    "tree-sitter-typescript>=0.23",
]
```

Also add `"pydantic>=2"` (already a transitive dep of mcp, but pin it explicitly so we can use it directly).

- [ ] **Step 1.2: Install + verify**

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -c "from mcp.server.fastmcp import FastMCP; print(FastMCP.__module__)"
```

Expected: prints `mcp.server.fastmcp` (or similar). If the SDK API has shifted and `FastMCP` lives elsewhere, do `python -c "import mcp; print(dir(mcp.server))"` to find it and adjust subsequent tasks accordingly. Note any divergence in the implementer report.

- [ ] **Step 1.3: Confirm full suite still passes (no regressions from new dep)**

```bash
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
```

Expected: still 101/101 passing.

- [ ] **Step 1.4: Commit**

```bash
git add pyproject.toml
git -c user.email=aniru@local -c user.name=Aniru commit -m "chore(deps): add mcp + pydantic for the MCP server"
```

---

## Task 2: Schema v3 — `symbols_fts` virtual table

**Files:**
- Modify: `src/repolens/store/schema.py`
- Modify: `src/repolens/store/connection.py`
- Modify: `tests/store/test_schema.py`
- Modify: `tests/store/test_connection.py`

FTS5 virtual table backing the `conceptual` tool's keyword-fuzzy lookup over L1 fields.

- [ ] **Step 2.1: Add failing tests**

Append to `tests/store/test_schema.py`:

```python
def test_symbols_fts_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','virtual') "
        "AND name = 'symbols_fts'"
    ).fetchall()
    # SQLite reports FTS5 virtual tables as type='table' in sqlite_master.
    rows2 = cur.execute(
        "SELECT name FROM sqlite_master WHERE name = 'symbols_fts'"
    ).fetchall()
    assert rows2, "symbols_fts virtual table not created"


def test_schema_version_is_3():
    assert SCHEMA_VERSION == 3
```

Append to `tests/store/test_connection.py`:

```python
def test_open_migrates_v2_to_v3(tmp_db_path: Path):
    """A db at schema_version=2 should auto-migrate to 3 (adds symbols_fts)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    # Create just enough of v2 to exercise the migration: meta + symbols
    # (FTS5 references the symbols table content_rowid).
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '2');
        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            signature TEXT,
            byte_start INTEGER NOT NULL,
            byte_end INTEGER NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            commit_hash TEXT NOT NULL,
            is_public INTEGER NOT NULL DEFAULT 1,
            resolution TEXT NOT NULL DEFAULT 'full'
        );
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE name='symbols_fts'"
        ).fetchall()
        assert len(rows) == 1
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()
```

- [ ] **Step 2.2: Run tests; confirm failure**

```bash
.venv/Scripts/python.exe -m pytest tests/store -v
```

Expected: 2 new failures.

- [ ] **Step 2.3: Bump schema and add table**

In `src/repolens/store/schema.py`, change `SCHEMA_VERSION = 2` to `SCHEMA_VERSION = 3`. Insert this statement into `SCHEMA_STATEMENTS` IMMEDIATELY BEFORE the final `INSERT OR REPLACE INTO meta` statement:

```python
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
        name,
        qualified_name,
        signature,
        content='symbols',
        content_rowid='id',
        tokenize='porter'
    );
    """,
```

- [ ] **Step 2.4: Add v2→v3 migration**

In `src/repolens/store/connection.py`, add an entry to the `_MIGRATIONS` dict for version 2:

```python
    2: [
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
            name,
            qualified_name,
            signature,
            content='symbols',
            content_rowid='id',
            tokenize='porter'
        );
        """,
        # Backfill: rebuild FTS index from existing symbols rows.
        "INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild');",
    ],
```

- [ ] **Step 2.5: Run tests; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/store -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/store tests/store
```

Expected: all green.

- [ ] **Step 2.6: Commit**

```bash
git add src/repolens/store/schema.py src/repolens/store/connection.py tests/store/test_schema.py tests/store/test_connection.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): schema v3 — add symbols_fts virtual table + v2→v3 migration"
```

---

## Task 3: Maintain `symbols_fts` in writes + reindex

**Files:**
- Modify: `src/repolens/store/writes.py`
- Modify: `src/repolens/indexer/orchestrator.py`
- Modify: `src/repolens/incremental/reindex.py`
- Modify: `tests/store/test_writes.py`

Insertions and deletes must keep the FTS table in sync. We use FTS5's `INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')` pattern at the end of each write transaction. This is the simplest correct approach for v1 — premature optimization (incremental FTS triggers) waits for a benchmark showing it matters.

- [ ] **Step 3.1: Add a failing test**

Append to `tests/store/test_writes.py`:

```python
def test_inserted_symbol_is_searchable_via_fts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="rate_limit", qualified_name="x.rate_limit",
            kind="function", signature="def rate_limit(req) -> bool",
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="d" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        # Rebuild FTS so the row is searchable.
        conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE id IN ("
            "  SELECT rowid FROM symbols_fts WHERE symbols_fts MATCH 'rate'"
            ")"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["qualified_name"] == "x.rate_limit"
    finally:
        conn.close()
```

- [ ] **Step 3.2: Run; verify it passes (no implementation change needed)**

```bash
.venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v
```

Expected: passes — the FTS rebuild is invoked inside the test.

If it fails, the FTS table isn't being created or `INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')` isn't valid syntax for the SQLite version installed. Investigate.

- [ ] **Step 3.3: Add the rebuild call to `full_reindex`**

In `src/repolens/indexer/orchestrator.py`, find the `set_meta(conn, "last_indexed_commit", commit_hash)` line (it's the last write in the transaction) and add IMMEDIATELY BEFORE it:

```python
            # Rebuild FTS index so symbol-text searches see the new rows.
            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
```

- [ ] **Step 3.4: Add the rebuild call to `incremental_reindex`**

In `src/repolens/incremental/reindex.py`, find the `set_meta(conn, "last_indexed_commit", head)` line (inside `with conn:` after Step 3 call-linking) and add IMMEDIATELY BEFORE it:

```python
            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
```

- [ ] **Step 3.5: Run full suite + ruff**

```bash
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src tests
```

Expected: all green.

- [ ] **Step 3.6: Commit**

```bash
git add src/repolens/indexer/orchestrator.py src/repolens/incremental/reindex.py tests/store/test_writes.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(indexer): rebuild symbols_fts on every full + incremental reindex"
```

---

## Task 4: Pydantic types for tool I/O

**Files:**
- Create: `src/repolens/server/__init__.py`
- Create: `src/repolens/server/types.py`
- Create: `tests/server/__init__.py`
- Create: `tests/server/test_types.py`

Define every model the tools return. These are SHARED across tools and across tests, so they get their own module.

- [ ] **Step 4.1: Create empty `src/repolens/server/__init__.py` and `tests/server/__init__.py`**

- [ ] **Step 4.2: Write the failing test**

Create `tests/server/test_types.py`:

```python
from repolens.server.types import (
    CallSite,
    ChangesDelta,
    CursorUnknown,
    Provenance,
    RepoOverview,
    SymbolDetail,
    SymbolRef,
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
```

- [ ] **Step 4.3: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_types.py -v
```

Expected: 6 ImportErrors.

- [ ] **Step 4.4: Implement types**

Create `src/repolens/server/types.py`:

```python
"""Pydantic models for MCP tool input and output.

Every model is `frozen=True`-equivalent (pydantic v2 ConfigDict) — tool
results are immutable values that flow back to the AI client. Provenance is
embedded everywhere a symbol is referenced so callers can verify any claim.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


_FROZEN = ConfigDict(frozen=True)


class Provenance(BaseModel):
    model_config = _FROZEN
    file: str
    byte_start: int
    byte_end: int
    line_start: int
    line_end: int
    content_hash: str
    commit_hash: str


SymbolKind = Literal[
    "function", "method", "class", "async_function", "property", "module",
]


class SymbolRef(BaseModel):
    model_config = _FROZEN
    name: str
    qualified_name: str
    kind: SymbolKind
    signature: str | None
    is_public: bool
    resolution: Literal["full", "partial"]
    provenance: Provenance


class CallSite(BaseModel):
    model_config = _FROZEN
    caller: SymbolRef
    callee_name: str
    callee_qualified_name: str | None
    line: int
    byte_start: int
    byte_end: int


class SymbolDetail(BaseModel):
    model_config = _FROZEN
    symbol: SymbolRef
    level: Literal[1, 2, 3]
    summary: str | None  # populated when level>=2 AND L2 cache hit (Plan 04)
    source: str | None   # populated when level == 3


class RepoOverview(BaseModel):
    model_config = _FROZEN
    head_commit: str
    languages: dict[str, int]                # {"python": 71, "typescript": 4}
    top_packages: list[str]                  # repo-relative dotted names
    entry_points: list[str]                  # qualified names of `if __name__` modules / setup.py scripts / etc.
    framework_signals: list[str]             # ["fastapi", "django", ...] — empty in Plan 03


class CursorUnknown(BaseModel):
    model_config = _FROZEN
    kind: Literal["cursor_unknown"] = "cursor_unknown"
    current_head: str
    reason: Literal["not_in_history", "older_than_horizon", "rebuilt"]
    fallback: RepoOverview


class ChangesDelta(BaseModel):
    model_config = _FROZEN
    kind: Literal["changes"] = "changes"
    from_commit: str
    to_commit: str
    added_files: list[str]
    modified_files: list[str]
    deleted_files: list[str]
    added_symbols: list[SymbolRef]
```

- [ ] **Step 4.5: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_types.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 6 passed; ruff clean.

- [ ] **Step 4.6: Commit**

```bash
git add src/repolens/server/__init__.py src/repolens/server/types.py tests/server/__init__.py tests/server/test_types.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): pydantic types for MCP tool I/O (Provenance, SymbolRef, etc.)"
```

---

## Task 5: Shared `indexed_repo` fixture for server tests

**Files:**
- Create: `tests/server/conftest.py`

Server tests need a fully-populated L1 index against the `tiny_python_repo` fixture. Building it once per test is OK (full_reindex is fast on the tiny fixture), but a dedicated fixture keeps each test focused.

- [ ] **Step 5.1: Create the fixture**

Create `tests/server/conftest.py`:

```python
"""Shared fixtures for MCP server tool tests."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


@pytest.fixture
def indexed_repo(
    git_python_repo: Callable[[], Path],
) -> Iterator[tuple[Path, sqlite3.Connection]]:
    """Materialize tiny_python_repo as a git repo, run full_reindex, yield (repo, conn)."""
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))
    conn = open_store(db)
    try:
        yield repo, conn
    finally:
        conn.close()
```

- [ ] **Step 5.2: Verify collection still works**

```bash
.venv/Scripts/python.exe -m pytest --collect-only -q 2>&1 | tail -3
```

- [ ] **Step 5.3: Commit**

```bash
git add tests/server/conftest.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(server): add indexed_repo fixture for tool tests"
```

---

## Task 6: Tool — `pinpoint`

**Files:**
- Create: `src/repolens/server/tools/__init__.py`
- Create: `src/repolens/server/tools/pinpoint.py`
- Create: `tests/server/test_pinpoint.py`

Exact symbol lookup. L1 only.

- [ ] **Step 6.1: Create `src/repolens/server/tools/__init__.py`** (empty)

- [ ] **Step 6.2: Write the failing test**

Create `tests/server/test_pinpoint.py`:

```python
from repolens.server.tools.pinpoint import pinpoint


def test_pinpoint_finds_top_level_function(indexed_repo):
    repo, conn = indexed_repo
    results = pinpoint(conn, name="authenticate")
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames


def test_pinpoint_can_filter_by_kind(indexed_repo):
    repo, conn = indexed_repo
    classes = pinpoint(conn, name="User", kind="class")
    assert all(r.kind == "class" for r in classes)
    assert any(r.qualified_name == "pkg.auth.User" for r in classes)


def test_pinpoint_can_filter_by_file(indexed_repo):
    repo, conn = indexed_repo
    results = pinpoint(conn, name="authenticate", in_file="pkg/auth.py")
    assert len(results) == 1
    assert results[0].provenance.file == "pkg/auth.py"


def test_pinpoint_unknown_returns_empty(indexed_repo):
    repo, conn = indexed_repo
    results = pinpoint(conn, name="totally_made_up")
    assert results == []


def test_pinpoint_results_carry_provenance(indexed_repo):
    repo, conn = indexed_repo
    results = pinpoint(conn, name="authenticate")
    for r in results:
        assert r.provenance.file
        assert r.provenance.byte_end > r.provenance.byte_start
        assert len(r.provenance.content_hash) == 64
        assert len(r.provenance.commit_hash) == 40
```

- [ ] **Step 6.3: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_pinpoint.py -v
```

Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 6.4: Implement `pinpoint`**

Create `src/repolens/server/tools/pinpoint.py`:

```python
"""`pinpoint` — exact symbol lookup. L1 only."""
from __future__ import annotations

import sqlite3
from typing import Literal

from repolens.server.types import Provenance, SymbolRef


def pinpoint(
    conn: sqlite3.Connection,
    *,
    name: str,
    kind: Literal["function", "method", "class", "async_function", "property", "module", "any"] = "any",
    in_file: str | None = None,
    limit: int = 50,
) -> list[SymbolRef]:
    """Return symbols whose `name` exactly matches.

    Multiple matches are possible (same `name` in different files / containers).
    `kind="any"` (default) matches every symbol kind. `in_file` constrains to a
    single repo-relative path.
    """
    sql = [
        "SELECT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
        "WHERE s.name = ?",
    ]
    params: list[object] = [name]
    if kind != "any":
        sql.append("AND s.kind = ?")
        params.append(kind)
    if in_file is not None:
        sql.append("AND f.path = ?")
        params.append(in_file)
    sql.append("ORDER BY s.qualified_name LIMIT ?")
    params.append(limit)

    rows = conn.execute(" ".join(sql), params).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]


def _row_to_symbol_ref(row) -> SymbolRef:
    return SymbolRef(
        name=row["name"],
        qualified_name=row["qualified_name"],
        kind=row["kind"],
        signature=row["signature"],
        is_public=bool(row["is_public"]),
        resolution=row["resolution"],
        provenance=Provenance(
            file=row["path"],
            byte_start=row["byte_start"],
            byte_end=row["byte_end"],
            line_start=row["line_start"],
            line_end=row["line_end"],
            content_hash=row["content_hash"],
            commit_hash=row["commit_hash"],
        ),
    )
```

- [ ] **Step 6.5: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_pinpoint.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 5 passed, ruff clean.

- [ ] **Step 6.6: Commit**

```bash
git add src/repolens/server/tools/__init__.py src/repolens/server/tools/pinpoint.py tests/server/test_pinpoint.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): pinpoint tool — exact symbol lookup, L1-only"
```

---

## Task 7: Tool — `callers`

**Files:**
- Create: `src/repolens/server/tools/callers.py`
- Create: `tests/server/test_callers.py`

Returns CallSite records for everything that calls a target symbol. 1-hop by default; transitive via recursive CTE.

- [ ] **Step 7.1: Write the failing test**

Create `tests/server/test_callers.py`:

```python
from repolens.server.tools.callers import callers


def test_callers_finds_direct_caller(indexed_repo):
    repo, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate")
    qnames = {s.caller.qualified_name for s in sites}
    # main.login_view calls authenticate.
    assert "main.login_view" in qnames


def test_callers_includes_call_site_metadata(indexed_repo):
    repo, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate")
    for s in sites:
        assert s.callee_name == "authenticate"
        assert s.byte_end > s.byte_start
        assert s.line >= 1


def test_callers_unknown_returns_empty(indexed_repo):
    repo, conn = indexed_repo
    assert callers(conn, qualified_name="nope.does_not_exist") == []


def test_callers_transitive_chains(indexed_repo):
    """check_password is called by authenticate, which is called by login_view.
    Transitive callers must include both authenticate AND login_view."""
    repo, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.User.check_password", transitive=True)
    qnames = {s.caller.qualified_name for s in sites}
    assert "pkg.auth.authenticate" in qnames
    assert "main.login_view" in qnames


def test_callers_respects_limit(indexed_repo):
    repo, conn = indexed_repo
    sites = callers(conn, qualified_name="pkg.auth.authenticate", limit=1)
    assert len(sites) <= 1
```

- [ ] **Step 7.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_callers.py -v
```

Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 7.3: Implement `callers`**

Create `src/repolens/server/tools/callers.py`:

```python
"""`callers` — who calls this symbol? L1 only."""
from __future__ import annotations

import sqlite3

from repolens.server.types import CallSite, Provenance, SymbolRef

__all__ = ["callers"]


def callers(
    conn: sqlite3.Connection,
    *,
    qualified_name: str,
    transitive: bool = False,
    limit: int = 50,
) -> list[CallSite]:
    """Return CallSite records for everything calling `qualified_name`.

    1-hop by default; with `transitive=True` walks the inverse call graph
    via a recursive CTE (capped by `limit` to bound runtime on cycles).
    """
    if transitive:
        return _transitive_callers(conn, qualified_name, limit)
    return _direct_callers(conn, qualified_name, limit)


def _direct_callers(
    conn: sqlite3.Connection, qualified_name: str, limit: int,
) -> list[CallSite]:
    rows = conn.execute(
        """
        SELECT
            c.callee_name AS callee_name,
            callee.qualified_name AS callee_qualified_name,
            c.byte_start AS call_byte_start,
            c.byte_end AS call_byte_end,
            caller.id AS caller_id, caller.name AS caller_name,
            caller.qualified_name AS caller_qualified_name,
            caller.kind AS caller_kind,
            caller.signature AS caller_signature,
            caller.byte_start AS caller_byte_start,
            caller.byte_end AS caller_byte_end,
            caller.line_start AS caller_line_start,
            caller.line_end AS caller_line_end,
            caller.content_hash AS caller_content_hash,
            caller.commit_hash AS caller_commit_hash,
            caller.is_public AS caller_is_public,
            caller.resolution AS caller_resolution,
            caller_file.path AS caller_path
        FROM symbols callee
        JOIN calls c ON c.callee_id = callee.id
        JOIN symbols caller ON caller.id = c.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        WHERE callee.qualified_name = ?
        ORDER BY caller.qualified_name
        LIMIT ?
        """,
        (qualified_name, limit),
    ).fetchall()
    return [_row_to_callsite(r) for r in rows]


def _transitive_callers(
    conn: sqlite3.Connection, qualified_name: str, limit: int,
) -> list[CallSite]:
    # Recursive CTE walks backward through the call graph, deduplicating by
    # caller_id. Each yielded row pairs the *most recent* call edge that led
    # the recursion to that caller — sufficient context for the CallSite.
    rows = conn.execute(
        """
        WITH RECURSIVE upstream(caller_id, callee_name, callee_qualified_name,
                                call_byte_start, call_byte_end, depth) AS (
            SELECT c.caller_id,
                   c.callee_name,
                   callee.qualified_name,
                   c.byte_start, c.byte_end,
                   1
            FROM symbols callee
            JOIN calls c ON c.callee_id = callee.id
            WHERE callee.qualified_name = ?
            UNION
            SELECT c.caller_id,
                   c.callee_name,
                   parent.qualified_name,
                   c.byte_start, c.byte_end,
                   u.depth + 1
            FROM upstream u
            JOIN symbols parent ON parent.id = u.caller_id
            JOIN calls c ON c.callee_id = parent.id
            WHERE u.depth < 50
        )
        SELECT DISTINCT
            u.callee_name AS callee_name,
            u.callee_qualified_name AS callee_qualified_name,
            u.call_byte_start AS call_byte_start,
            u.call_byte_end AS call_byte_end,
            caller.id AS caller_id, caller.name AS caller_name,
            caller.qualified_name AS caller_qualified_name,
            caller.kind AS caller_kind,
            caller.signature AS caller_signature,
            caller.byte_start AS caller_byte_start,
            caller.byte_end AS caller_byte_end,
            caller.line_start AS caller_line_start,
            caller.line_end AS caller_line_end,
            caller.content_hash AS caller_content_hash,
            caller.commit_hash AS caller_commit_hash,
            caller.is_public AS caller_is_public,
            caller.resolution AS caller_resolution,
            caller_file.path AS caller_path
        FROM upstream u
        JOIN symbols caller ON caller.id = u.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        ORDER BY caller.qualified_name
        LIMIT ?
        """,
        (qualified_name, limit),
    ).fetchall()
    return [_row_to_callsite(r) for r in rows]


def _row_to_callsite(row) -> CallSite:
    """Materialize the caller SymbolRef from the prefixed columns."""
    caller = SymbolRef(
        name=row["caller_name"],
        qualified_name=row["caller_qualified_name"],
        kind=row["caller_kind"],
        signature=row["caller_signature"],
        is_public=bool(row["caller_is_public"]),
        resolution=row["caller_resolution"],
        provenance=Provenance(
            file=row["caller_path"],
            byte_start=row["caller_byte_start"],
            byte_end=row["caller_byte_end"],
            line_start=row["caller_line_start"],
            line_end=row["caller_line_end"],
            content_hash=row["caller_content_hash"],
            commit_hash=row["caller_commit_hash"],
        ),
    )
    return CallSite(
        caller=caller,
        callee_name=row["callee_name"],
        callee_qualified_name=row["callee_qualified_name"],
        line=caller.provenance.line_start,
        byte_start=row["call_byte_start"],
        byte_end=row["call_byte_end"],
    )
```

- [ ] **Step 7.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_callers.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 5 passed, ruff clean.

- [ ] **Step 7.5: Commit**

```bash
git add src/repolens/server/tools/callers.py tests/server/test_callers.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): callers tool — direct + transitive callers via recursive CTE"
```

---

## Task 8: Tool — `drill`

**Files:**
- Create: `src/repolens/server/tools/drill.py`
- Create: `tests/server/test_drill.py`

Expand a symbol at level 1 (metadata), 2 (L2 summary — null until Plan 04), or 3 (raw source bytes from disk).

- [ ] **Step 8.1: Write the failing test**

Create `tests/server/test_drill.py`:

```python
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
    assert detail.summary is None  # L2 not built; Plan 04 fills this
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
```

- [ ] **Step 8.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_drill.py -v
```

Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 8.3: Implement `drill`**

Create `src/repolens/server/tools/drill.py`:

```python
"""`drill` — expand a symbol at level 1 (metadata), 2 (L2 summary), or 3 (source)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolDetail


def drill(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    qualified_name: str,
    level: Literal[1, 2, 3],
) -> SymbolDetail | None:
    """Return the symbol's metadata, L2 summary (if any), and/or raw source.

    `level=2` returns `summary=None` until Plan 04 populates the L2 cache.
    """
    row = conn.execute(
        "SELECT s.*, f.path AS path FROM symbols s "
        "JOIN files f ON f.id = s.file_id "
        "WHERE s.qualified_name = ? LIMIT 1",
        (qualified_name,),
    ).fetchone()
    if row is None:
        return None
    symbol = _row_to_symbol_ref(row)

    summary: str | None = None
    source: str | None = None
    if level == 3:
        abs_path = repo_root / row["path"]
        try:
            file_bytes = abs_path.read_bytes()
            source = file_bytes[row["byte_start"]: row["byte_end"]].decode(
                "utf-8", errors="replace"
            )
        except OSError:
            source = None

    return SymbolDetail(symbol=symbol, level=level, summary=summary, source=source)
```

- [ ] **Step 8.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_drill.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 4 passed, ruff clean.

- [ ] **Step 8.5: Commit**

```bash
git add src/repolens/server/tools/drill.py tests/server/test_drill.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): drill tool — L1 metadata + L0 source slice (L2 deferred to Plan 04)"
```

---

## Task 9: Tool — `repo_overview`

**Files:**
- Create: `src/repolens/server/tools/repo_overview.py`
- Create: `tests/server/test_repo_overview.py`

Cold-start summary. Plan 03 ships a structural-only version; Plan 04 will add LLM-generated framework signals.

- [ ] **Step 9.1: Write the failing test**

Create `tests/server/test_repo_overview.py`:

```python
from repolens.server.tools.repo_overview import repo_overview


def test_repo_overview_lists_languages_and_packages(indexed_repo):
    repo, conn = indexed_repo
    ov = repo_overview(conn)
    assert "python" in ov.languages
    assert ov.languages["python"] >= 3
    assert "pkg" in ov.top_packages or "main" in ov.top_packages
    assert ov.head_commit and len(ov.head_commit) == 40


def test_repo_overview_v1_has_no_framework_signals(indexed_repo):
    repo, conn = indexed_repo
    ov = repo_overview(conn)
    # Plan 03 ships [] — Plan 04 will populate this.
    assert ov.framework_signals == []
```

- [ ] **Step 9.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_repo_overview.py -v
```

Expected: 2 errors / `ModuleNotFoundError`.

- [ ] **Step 9.3: Implement `repo_overview`**

Create `src/repolens/server/tools/repo_overview.py`:

```python
"""`repo_overview` — cold-start structural summary."""
from __future__ import annotations

import sqlite3

from repolens.server.types import RepoOverview


def repo_overview(conn: sqlite3.Connection) -> RepoOverview:
    """Return a small structural overview of the indexed repo.

    Plan 03 ships:
    - languages: file count per language
    - top_packages: top-level dotted package names (top of `qualified_name` ladder)
    - entry_points: modules exposing a public `main` symbol or named "main"
    - framework_signals: empty in Plan 03 (Plan 04 fills via LLM)
    """
    head_row = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()
    head_commit = head_row["value"] if head_row else "0" * 40

    lang_rows = conn.execute(
        "SELECT language, COUNT(*) AS n FROM files WHERE deleted=0 "
        "GROUP BY language ORDER BY n DESC"
    ).fetchall()
    languages = {r["language"]: r["n"] for r in lang_rows}

    pkg_rows = conn.execute(
        """
        SELECT split_pkg AS pkg, COUNT(*) AS n FROM (
            SELECT CASE
                WHEN instr(qualified_name, '.') > 0
                    THEN substr(qualified_name, 1, instr(qualified_name, '.') - 1)
                ELSE qualified_name
            END AS split_pkg
            FROM symbols WHERE is_public=1
        )
        GROUP BY split_pkg ORDER BY n DESC LIMIT 10
        """
    ).fetchall()
    top_packages = [r["pkg"] for r in pkg_rows if r["pkg"]]

    entry_rows = conn.execute(
        "SELECT DISTINCT qualified_name FROM symbols "
        "WHERE name = 'main' AND kind IN ('function', 'async_function') "
        "ORDER BY qualified_name LIMIT 10"
    ).fetchall()
    entry_points = [r["qualified_name"] for r in entry_rows]

    return RepoOverview(
        head_commit=head_commit,
        languages=languages,
        top_packages=top_packages,
        entry_points=entry_points,
        framework_signals=[],
    )
```

- [ ] **Step 9.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_repo_overview.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 2 passed, ruff clean.

- [ ] **Step 9.5: Commit**

```bash
git add src/repolens/server/tools/repo_overview.py tests/server/test_repo_overview.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): repo_overview tool — structural v1 (Plan 04 adds framework signals)"
```

---

## Task 10: Tool — `compositional`

**Files:**
- Create: `src/repolens/server/tools/compositional.py`
- Create: `tests/server/test_compositional.py`

JOIN structural filters. Plan 03 supports `calls_pattern` (LIKE-pattern over `callee_name`) and `in_path`. The `role_tags` argument is accepted but matches nothing until Plan 04 populates L2.

- [ ] **Step 10.1: Write the failing test**

Create `tests/server/test_compositional.py`:

```python
from repolens.server.tools.compositional import compositional


def test_compositional_filters_by_calls_pattern(indexed_repo):
    """Find symbols that call pkg.db.* — pkg.auth.User.check_password calls db.get."""
    repo, conn = indexed_repo
    # The pattern is matched against callee.qualified_name OR calls.callee_name.
    # Jedi resolves `db.get(...)` to qualified_name "pkg.db.get".
    results = compositional(conn, calls_pattern="pkg.db.%")
    qnames = {r.qualified_name for r in results}
    # check_password calls db.get; seed calls db.put — both should appear.
    assert any(qn.endswith("check_password") or qn.endswith("seed")
               for qn in qnames)


def test_compositional_filters_by_in_path(indexed_repo):
    repo, conn = indexed_repo
    results = compositional(conn, in_path="pkg/auth.py")
    for r in results:
        assert r.provenance.file == "pkg/auth.py"


def test_compositional_role_tags_returns_empty_in_plan_03(indexed_repo):
    """L2 isn't populated; role_tags filter matches nothing."""
    repo, conn = indexed_repo
    results = compositional(conn, role_tags=["auth"])
    assert results == []


def test_compositional_combined_filters_and(indexed_repo):
    repo, conn = indexed_repo
    results = compositional(conn, in_path="pkg/auth.py", calls_pattern="check_password")
    paths = {r.provenance.file for r in results}
    assert paths == {"pkg/auth.py"}


def test_compositional_no_filters_returns_capped_list(indexed_repo):
    repo, conn = indexed_repo
    results = compositional(conn, limit=3)
    assert 0 <= len(results) <= 3
```

- [ ] **Step 10.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_compositional.py -v
```

Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 10.3: Implement `compositional`**

Create `src/repolens/server/tools/compositional.py`:

```python
"""`compositional` — JOIN structural filters (and role_tags placeholder for Plan 04)."""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def compositional(
    conn: sqlite3.Connection,
    *,
    role_tags: list[str] | None = None,
    calls_pattern: str | None = None,
    in_path: str | None = None,
    limit: int = 30,
) -> list[SymbolRef]:
    """Filter symbols by structural criteria.

    - `role_tags` requires the L2 semantic cache (Plan 04). In Plan 03,
      ANY non-empty `role_tags` filter returns an empty list because
      no L2 entries exist to JOIN against.
    - `calls_pattern` is a SQL LIKE pattern matched against
      `calls.callee_name` for any call originating in the symbol.
    - `in_path` is an exact repo-relative file path match.
    """
    if role_tags:
        # L2 is empty in Plan 03 — short-circuit. Plan 04 replaces this.
        return []

    sql = [
        "SELECT DISTINCT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
    ]
    where: list[str] = []
    params: list[object] = []

    if calls_pattern is not None:
        # Match against callee_qualified_name (preferred — Jedi-resolved fully
        # qualified identifier) OR callee_name (the textual identifier at the
        # call site). This lets users write "pkg.db.%" or just "get".
        sql.append(
            "JOIN calls c ON c.caller_id = s.id "
            "LEFT JOIN symbols callee_sym ON callee_sym.id = c.callee_id"
        )
        where.append("(callee_sym.qualified_name LIKE ? OR c.callee_name LIKE ?)")
        params.extend([calls_pattern, calls_pattern])
    if in_path is not None:
        where.append("f.path = ?")
        params.append(in_path)

    if where:
        sql.append("WHERE " + " AND ".join(where))
    sql.append("ORDER BY s.qualified_name LIMIT ?")
    params.append(limit)

    rows = conn.execute(" ".join(sql), params).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]
```

- [ ] **Step 10.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_compositional.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 5 passed, ruff clean.

- [ ] **Step 10.5: Commit**

```bash
git add src/repolens/server/tools/compositional.py tests/server/test_compositional.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): compositional tool — calls_pattern + in_path (role_tags deferred to Plan 04)"
```

---

## Task 11: Tool — `conceptual`

**Files:**
- Create: `src/repolens/server/tools/conceptual.py`
- Create: `tests/server/test_conceptual.py`

Keyword-fuzzy lookup via FTS5 over L1 (`name`, `qualified_name`, `signature`). Plan 04 will add an L2 FTS5 and prefer that.

- [ ] **Step 11.1: Write the failing test**

Create `tests/server/test_conceptual.py`:

```python
from repolens.server.tools.conceptual import conceptual


def test_conceptual_finds_by_keyword_in_qualified_name(indexed_repo):
    repo, conn = indexed_repo
    results = conceptual(conn, query="auth")
    qnames = {r.qualified_name for r in results}
    # pkg.auth.* should match
    assert any(qn.startswith("pkg.auth.") for qn in qnames)


def test_conceptual_finds_by_keyword_in_signature(indexed_repo):
    repo, conn = indexed_repo
    results = conceptual(conn, query="password")
    qnames = {r.qualified_name for r in results}
    # check_password's signature has 'password' in it
    assert any("check_password" in qn for qn in qnames)


def test_conceptual_unknown_keyword_returns_empty(indexed_repo):
    repo, conn = indexed_repo
    results = conceptual(conn, query="unicornsparkles")
    assert results == []


def test_conceptual_respects_limit(indexed_repo):
    repo, conn = indexed_repo
    results = conceptual(conn, query="auth", limit=1)
    assert len(results) <= 1
```

- [ ] **Step 11.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_conceptual.py -v
```

Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 11.3: Implement `conceptual`**

Create `src/repolens/server/tools/conceptual.py`:

```python
"""`conceptual` — keyword-fuzzy symbol lookup via FTS5 over L1 fields.

In Plan 03 the FTS5 index is built from `symbols.name`, `qualified_name`,
and `signature`. In Plan 04 we add a richer L2-summary-backed FTS5 table
(`semantic_cache_fts`) and switch this tool to prefer it.
"""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def conceptual(
    conn: sqlite3.Connection,
    *,
    query: str,
    role_tags: list[str] | None = None,
    limit: int = 10,
) -> list[SymbolRef]:
    """Return symbols whose L1 text fields match `query` via FTS5 BM25 ranking."""
    if role_tags:
        # role_tags filter is L2-only; without it we return [] in Plan 03.
        return []

    rows = conn.execute(
        """
        SELECT s.*, f.path AS path, bm25(symbols_fts) AS rank
        FROM symbols_fts
        JOIN symbols s ON s.id = symbols_fts.rowid
        JOIN files f ON f.id = s.file_id
        WHERE symbols_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (query, limit),
    ).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]
```

- [ ] **Step 11.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_conceptual.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 4 passed, ruff clean.

- [ ] **Step 11.5: Commit**

```bash
git add src/repolens/server/tools/conceptual.py tests/server/test_conceptual.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): conceptual tool — FTS5 BM25 over L1 (Plan 04 adds L2 layer)"
```

---

## Task 12: Tool — `changes_since`

**Files:**
- Create: `src/repolens/server/tools/changes_since.py`
- Create: `tests/server/test_changes_since.py`

The flagship tool. Plan 03 ships a file-level delta; Plan 04 adds the rich rename/signature-change semantic delta.

`changes_since(last_commit_hash)` looks the cursor up in `commit_history`. If found, computes a file-level delta from `git diff` between `last_commit_hash` and `meta.last_indexed_commit`. If not found, returns `CursorUnknown` with a `repo_overview` fallback.

- [ ] **Step 12.1: Write the failing test**

Create `tests/server/test_changes_since.py`:

```python
import subprocess
from pathlib import Path

from repolens.incremental.reindex import incremental_reindex
from repolens.server.tools.changes_since import changes_since
from repolens.server.types import ChangesDelta, CursorUnknown


def _git_commit(repo: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )


def test_changes_since_unknown_cursor_returns_cursor_unknown(indexed_repo):
    repo, conn = indexed_repo
    res = changes_since(conn, repo_root=repo, last_commit_hash="f" * 40)
    assert isinstance(res, CursorUnknown)
    assert res.reason in ("not_in_history", "older_than_horizon", "rebuilt")
    assert res.fallback.head_commit
    assert len(res.current_head) == 40


def test_changes_since_same_commit_returns_empty_delta(indexed_repo):
    repo, conn = indexed_repo
    last = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()["value"]
    res = changes_since(conn, repo_root=repo, last_commit_hash=last)
    assert isinstance(res, ChangesDelta)
    assert res.from_commit == last
    assert res.to_commit == last
    assert res.added_files == []
    assert res.modified_files == []
    assert res.deleted_files == []


def test_changes_since_after_commit_returns_delta(indexed_repo):
    repo, conn = indexed_repo
    cursor = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()["value"]
    # Add a file + reindex.
    (repo / "newmod.py").write_text("def fresh(): return 1\n")
    _git_commit(repo, "add newmod")
    incremental_reindex(repo_root=repo, db_path=repo / ".repolens" / "index.db")

    res = changes_since(conn, repo_root=repo, last_commit_hash=cursor)
    assert isinstance(res, ChangesDelta)
    assert "newmod.py" in res.added_files
    qnames = {s.qualified_name for s in res.added_symbols}
    assert "newmod.fresh" in qnames
```

- [ ] **Step 12.2: Run; verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_changes_since.py -v
```

Expected: 3 errors / `ModuleNotFoundError`.

- [ ] **Step 12.3: Implement `changes_since`**

Create `src/repolens/server/tools/changes_since.py`:

```python
"""`changes_since` — file-level delta from a cursor commit to last_indexed_commit.

Plan 03 ships file-level granularity (added/modified/deleted files plus
`added_symbols` for new files). Plan 04 will replace this with a semantic
delta that tracks renames and signature changes via L2 cache snapshots.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.incremental.diff import diff_files_between
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.tools.repo_overview import repo_overview
from repolens.server.types import ChangesDelta, CursorUnknown, SymbolRef


def changes_since(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_commit_hash: str,
) -> ChangesDelta | CursorUnknown:
    """Return a delta from `last_commit_hash` to `meta.last_indexed_commit`.

    On unknown cursor (not in `commit_history` and not currently indexed):
    return `CursorUnknown` with a `repo_overview` fallback so the AI can
    re-anchor.
    """
    head_row = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()
    head = head_row["value"] if head_row else None
    if head is None:
        # Index has never been built — treat as cursor unknown.
        return CursorUnknown(
            current_head="0" * 40,
            reason="rebuilt",
            fallback=repo_overview(conn),
        )

    if last_commit_hash == head:
        return ChangesDelta(
            from_commit=head, to_commit=head,
            added_files=[], modified_files=[], deleted_files=[], added_symbols=[],
        )

    # Validate cursor: must be in commit_history OR equal to a known commit.
    in_history = conn.execute(
        "SELECT 1 FROM commit_history WHERE commit_hash = ?", (last_commit_hash,)
    ).fetchone() is not None
    if not in_history:
        # Determine specific reason if we can: 'rebuilt' if cursor came from a
        # truncation event we can't see; 'older_than_horizon' if the table is
        # full and cursor is plausibly an old commit; 'not_in_history' otherwise.
        oldest = conn.execute(
            "SELECT commit_hash FROM commit_history ORDER BY seq ASC LIMIT 1"
        ).fetchone()
        reason: str = "not_in_history"
        if oldest is not None:
            n = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
            if n >= 200:
                reason = "older_than_horizon"
        return CursorUnknown(
            current_head=head,
            reason=reason,
            fallback=repo_overview(conn),
        )

    # Cursor is good — compute file-level diff.
    try:
        entries = diff_files_between(repo_root, last_commit_hash, head)
    except Exception:
        return CursorUnknown(
            current_head=head, reason="rebuilt", fallback=repo_overview(conn),
        )

    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    for e in entries:
        if e.status == "A":
            added.append(e.path)
        elif e.status in ("M", "T"):
            modified.append(e.path)
        elif e.status == "D":
            deleted.append(e.path)
        elif e.status in ("R", "C"):
            added.append(e.path)
            if e.old_path is not None:
                deleted.append(e.old_path)

    added_symbols: list[SymbolRef] = []
    if added:
        placeholders = ",".join("?" * len(added))
        rows = conn.execute(
            f"""
            SELECT s.*, f.path AS path FROM symbols s
            JOIN files f ON f.id = s.file_id
            WHERE f.path IN ({placeholders})
            ORDER BY s.qualified_name LIMIT 200
            """,
            added,
        ).fetchall()
        added_symbols = [_row_to_symbol_ref(r) for r in rows]

    return ChangesDelta(
        from_commit=last_commit_hash,
        to_commit=head,
        added_files=added,
        modified_files=modified,
        deleted_files=deleted,
        added_symbols=added_symbols,
    )
```

- [ ] **Step 12.4: Run; verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_changes_since.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: 3 passed, ruff clean.

- [ ] **Step 12.5: Commit**

```bash
git add src/repolens/server/tools/changes_since.py tests/server/test_changes_since.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): changes_since tool — file-level delta v1 + CursorUnknown fallback"
```

---

## Task 13: MCP server app + `repolens serve` CLI

**Files:**
- Create: `src/repolens/server/app.py`
- Create: `src/repolens/cli/serve.py`
- Create: `tests/cli/test_serve.py`
- Modify: `src/repolens/cli/main.py`

Wires every tool into a `FastMCP` server reachable via stdio. `repolens serve` opens the index, instantiates the server, runs forever on stdio.

- [ ] **Step 13.1: Write the failing CLI smoke test**

Create `tests/cli/test_serve.py`:

```python
from click.testing import CliRunner

from repolens.cli.main import cli


def test_serve_help_shows_command():
    runner = CliRunner()
    res = runner.invoke(cli, ["serve", "--help"])
    assert res.exit_code == 0
    assert "Start the MCP" in res.output or "stdio" in res.output


def test_serve_errors_on_missing_index(tmp_path):
    runner = CliRunner()
    res = runner.invoke(cli, ["serve", "--repo", str(tmp_path)])
    assert res.exit_code != 0
    assert "index" in res.output.lower() or "init" in res.output.lower()
```

- [ ] **Step 13.2: Implement the FastMCP app**

Create `src/repolens/server/app.py`:

```python
"""FastMCP server wiring all seven repolens tools.

The server is parameterized by an open `sqlite3.Connection` and the repo root.
Tool function bodies are imported from `repolens.server.tools.*` so they stay
unit-testable without an MCP transport.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from repolens.server.tools.callers import callers as _callers
from repolens.server.tools.changes_since import changes_since as _changes_since
from repolens.server.tools.compositional import compositional as _compositional
from repolens.server.tools.conceptual import conceptual as _conceptual
from repolens.server.tools.drill import drill as _drill
from repolens.server.tools.pinpoint import pinpoint as _pinpoint
from repolens.server.tools.repo_overview import repo_overview as _repo_overview


def build_server(*, conn: sqlite3.Connection, repo_root: Path) -> FastMCP:
    """Construct a FastMCP instance with all seven tools registered."""
    server = FastMCP("repolens")

    @server.tool()
    def pinpoint(
        name: str,
        kind: Literal[
            "function", "method", "class", "async_function", "property", "module", "any",
        ] = "any",
        in_file: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Exact symbol lookup by name."""
        return [r.model_dump() for r in _pinpoint(
            conn, name=name, kind=kind, in_file=in_file, limit=limit,
        )]

    @server.tool()
    def callers(
        qualified_name: str,
        transitive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        """Find call sites for a symbol (1-hop or transitive)."""
        return [r.model_dump() for r in _callers(
            conn, qualified_name=qualified_name, transitive=transitive, limit=limit,
        )]

    @server.tool()
    def compositional(
        role_tags: list[str] | None = None,
        calls_pattern: str | None = None,
        in_path: str | None = None,
        limit: int = 30,
    ) -> list[dict]:
        """Filter symbols by structural criteria (calls_pattern + in_path)."""
        return [r.model_dump() for r in _compositional(
            conn, role_tags=role_tags, calls_pattern=calls_pattern,
            in_path=in_path, limit=limit,
        )]

    @server.tool()
    def conceptual(
        query: str,
        role_tags: list[str] | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Keyword-fuzzy symbol lookup via FTS5."""
        return [r.model_dump() for r in _conceptual(
            conn, query=query, role_tags=role_tags, limit=limit,
        )]

    @server.tool()
    def changes_since(last_commit_hash: str) -> dict:
        """Structural delta from `last_commit_hash` to HEAD."""
        return _changes_since(
            conn, repo_root=repo_root, last_commit_hash=last_commit_hash,
        ).model_dump()

    @server.tool()
    def drill(qualified_name: str, level: Literal[1, 2, 3] = 1) -> dict | None:
        """Expand a symbol at level 1 (metadata), 2 (L2 summary), or 3 (source)."""
        result = _drill(
            conn, repo_root=repo_root, qualified_name=qualified_name, level=level,
        )
        return result.model_dump() if result else None

    @server.tool()
    def repo_overview() -> dict:
        """Return a structural summary of the indexed repository."""
        return _repo_overview(conn).model_dump()

    return server
```

- [ ] **Step 13.3: Implement the CLI command**

Create `src/repolens/cli/serve.py`:

```python
"""`repolens serve` — start the MCP stdio server."""
from __future__ import annotations

from pathlib import Path

import click

from repolens.server.app import build_server
from repolens.store.connection import SchemaTooNewError, open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    def serve(repo: str) -> None:
        """Start the MCP stdio server for the indexed repository."""
        repo_path = Path(repo).resolve()
        db_path = repo_path / ".repolens" / "index.db"
        if not db_path.exists():
            raise click.ClickException(
                f"no index at {db_path} — run 'repolens init' first."
            )
        try:
            conn = open_store(db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e

        server = build_server(conn=conn, repo_root=repo_path)
        # FastMCP.run blocks on stdio until the client disconnects.
        server.run(transport="stdio")
```

- [ ] **Step 13.4: Wire `serve` into `cli/main.py`**

Replace `src/repolens/cli/main.py` contents with:

```python
"""click root group."""
from __future__ import annotations

import click

from repolens import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="repolens")
def cli() -> None:
    """repolens — local-first MCP code index."""


from repolens.cli.doctor import register as _register_doctor  # noqa: E402
from repolens.cli.init import register as _register_init  # noqa: E402
from repolens.cli.reindex import register as _register_reindex  # noqa: E402
from repolens.cli.serve import register as _register_serve  # noqa: E402
from repolens.cli.version import register as _register_version  # noqa: E402

_register_version(cli)
_register_init(cli)
_register_doctor(cli)
_register_reindex(cli)
_register_serve(cli)
```

- [ ] **Step 13.5: Run + verify**

```bash
.venv/Scripts/python.exe -m pytest tests/cli/test_serve.py -v
.venv/Scripts/python.exe -m repolens serve --help
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src tests
```

Expected: serve smoke tests pass; help text shown; full suite green; ruff clean.

- [ ] **Step 13.6: Commit**

```bash
git add src/repolens/server/app.py src/repolens/cli/serve.py src/repolens/cli/main.py tests/cli/test_serve.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(cli): 'repolens serve' starts FastMCP stdio server with all 7 tools"
```

---

## Task 14: MCP integration test + dogfooding + README

**Files:**
- Create: `tests/integration/test_mcp_server_e2e.py`
- Modify: `D:/project_something/README.md`

End-to-end: spin up `repolens serve` in a subprocess, talk to it over stdio using `mcp.client`, verify the seven tools respond correctly. Then dogfood manually.

- [ ] **Step 14.1: Write the integration test**

Create `tests/integration/test_mcp_server_e2e.py`:

```python
"""End-to-end MCP protocol test: subprocess server + in-process client."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_server_lists_seven_tools(tiny_repo_path: Path, tmp_path: Path):
    """Spin up the server, list tools, assert all seven names are present."""
    work = tmp_path / "mcp_e2e"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")

    # Build the index up-front (the server doesn't auto-init).
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work)],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            expected = {
                "pinpoint", "callers", "compositional", "conceptual",
                "changes_since", "drill", "repo_overview",
            }
            assert expected.issubset(names), f"missing: {expected - names}"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_pinpoint_returns_authenticate(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "mcp_pinpoint"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work)],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("pinpoint", {"name": "authenticate"})
            # result.content is a list of content blocks. The structured payload
            # for FastMCP-returned dicts is in `result.structuredContent` (when
            # available) or as JSON text in the first content block.
            text = result.content[0].text if result.content else ""
            assert "pkg.auth.authenticate" in text
```

- [ ] **Step 14.2: Add `pytest-asyncio` to dev deps if not already present**

In `pyproject.toml`, the `[project.optional-dependencies] dev = [...]` block should contain `"pytest-asyncio>=0.23"`. If not, add it. Also add an asyncio_mode setting under `[tool.pytest.ini_options]`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers --tb=short"
asyncio_mode = "auto"
markers = [
    "integration: end-to-end tests that exercise the full pipeline",
]
```

Then reinstall:

```bash
.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

- [ ] **Step 14.3: Run the integration test**

```bash
.venv/Scripts/python.exe -m pytest tests/integration/test_mcp_server_e2e.py -v -m integration
```

Expected: 2 passed.

If the MCP client API has shifted (the import paths for `ClientSession` / `StdioServerParameters` / `stdio_client` are version-dependent), debug by inspecting `python -c "import mcp; help(mcp)"` and adjust imports. Don't disable the test.

- [ ] **Step 14.4: Run full suite + coverage + ruff**

```bash
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m pytest --cov=src/repolens --cov-report=term 2>&1 | tail -5
.venv/Scripts/python.exe -m ruff check src tests
```

Expected: full suite green; coverage ≥ 85% overall; ruff clean.

- [ ] **Step 14.5: Update the README**

Replace `D:/project_something/README.md` with:

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 03 (MCP server + 7 tools) complete. See [docs/plans](docs/plans).

## Try it (developer install)

```bash
git clone <this repo>
cd project_something
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # Windows
# or:                  source .venv/bin/activate && pip install -e ".[dev]"   # Unix
.venv/Scripts/python.exe -m pytest                     # full suite should pass
```

## Index a Python repository, keep it up to date, and serve over MCP

```bash
cd /path/to/your/python/repo
python -m repolens init        # builds .repolens/index.db; installs git hooks
python -m repolens serve       # start the MCP stdio server (Ctrl-C to stop)
```

Hook up `repolens serve` to Claude Desktop / Claude Code by adding to your MCP config (e.g. `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "repolens": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["-m", "repolens", "serve", "--repo", "/absolute/path/to/your/repo"]
    }
  }
}
```

The server exposes seven tools: `pinpoint`, `callers`, `compositional`, `conceptual`, `changes_since`, `drill`, `repo_overview`. See [the spec](docs/specs/2026-05-10-repolens-design.md) §3 for argument shapes.

## Roadmap

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | done | diff-driven updates, post-commit hooks |
| 03 — MCP server + 7 tools | done | AI consumption surface (FastMCP stdio) |
| 04 — L2 lazy semantic cache + delta computer | upcoming | Ollama-backed summaries; rich changes_since |
| 05 — L3 embeddings | deferred | conceptual queries via FTS5 in v1 |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
```

- [ ] **Step 14.6: Dogfooding (manual diagnostic)**

Run these commands manually and visually inspect:

```bash
cd "D:/project_something"
rm -rf .repolens
.venv/Scripts/python.exe -m repolens init --repo .
# In one terminal:
.venv/Scripts/python.exe -m repolens serve --repo .
```

In a second terminal, talk to the server with a small Python REPL using `mcp.client.stdio.stdio_client`. Verify each of the seven tools returns sensible results against the repolens self-index. (You can also quickly test by piping a JSON-RPC handshake through stdin.) Document any rough edges.

- [ ] **Step 14.7: Commit + final wrap-up**

```bash
git add tests/integration/test_mcp_server_e2e.py pyproject.toml README.md
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(integration): MCP stdio server end-to-end + Plan 03 README/docs"
```

If the dogfooding pass surfaces any bug (Plan-01 and Plan-02 dogfooding both did), file a fix-up commit on this branch BEFORE the final review.

---

## Plan 03 — Done

After Task 14, you should have:
- 14 tasks completed, ~30 commits.
- New modules: `server/types.py`, `server/app.py`, `server/tools/{pinpoint,callers,compositional,conceptual,changes_since,drill,repo_overview}.py`, `cli/serve.py`.
- Schema bumped to v3 (forward migration v2→v3 adds `symbols_fts`).
- All Plan 01 + 02 tests still pass; ~30+ new tests added.
- `python -m repolens serve` runs an MCP stdio server backed by the L1 index.
- A real MCP client (Claude Desktop / Claude Code) can connect and call all 7 tools.

**What ships at end of Plan 03:** the user can hook `repolens serve` into Claude Desktop and an AI agent can immediately use `pinpoint`, `callers`, `changes_since`, etc. to navigate the user's codebase. Most tools return useful answers right away; tools that depend on the L2 cache (`role_tags` filtering, `level=2` drilling, semantic deltas) gracefully report empty/null until Plan 04 ships.

**What's still deferred:** L2 lazy semantic cache + Ollama integration (Plan 04); rich rename/signature-change deltas in `changes_since` (Plan 04); benchmark (Plan 06); polish + demo (Plan 07).
