# repolens — Plan 01: L1 Indexer Foundation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a working `repolens init` that walks a Python repository, parses every file with tree-sitter, resolves Python semantics with Jedi, and writes an L1 (structural) SQLite index — fully tested end-to-end on a golden-repo fixture.

**Architecture:** Layered modules with single-responsibility files: `store/` owns SQLite, `walker/` enumerates files, `parsers/` extracts symbols (one module per language family), `resolver/` adds Python semantic info via Jedi, `indexer/` orchestrates the pipeline in parallel, `cli/` wires everything to click commands. Every module is independently unit-tested; one integration test exercises the whole pipeline against a frozen-commit Python fixture.

**Tech Stack:** Python 3.11+, click, py-tree-sitter (with tree-sitter-python and tree-sitter-language-pack), Jedi, sqlite3 stdlib, pathspec for gitignore handling, pytest, ruff for linting/formatting.

---

## File Structure (created by this plan)

```
D:/project_something/
├── pyproject.toml                       # deps + tool config (ruff, pytest)
├── .python-version                      # 3.11
├── README.md                            # minimal stub
├── src/
│   └── repolens/
│       ├── __init__.py                  # version
│       ├── __main__.py                  # python -m repolens entrypoint
│       ├── cli/
│       │   ├── __init__.py
│       │   ├── main.py                  # click root group
│       │   ├── version.py               # `repolens version`
│       │   ├── init.py                  # `repolens init`
│       │   └── doctor.py                # `repolens doctor` (minimal v1)
│       ├── store/
│       │   ├── __init__.py
│       │   ├── schema.py                # SQL schema as constants
│       │   ├── connection.py            # sqlite connect + migrate
│       │   └── writes.py                # bulk insert / upsert helpers
│       ├── walker/
│       │   ├── __init__.py
│       │   └── walker.py                # file enumeration + ignore filtering
│       ├── parsers/
│       │   ├── __init__.py
│       │   ├── base.py                  # Symbol / ParseResult dataclasses
│       │   ├── tree_sitter_setup.py     # parser initialization
│       │   ├── python_parser.py         # Python symbol extraction
│       │   └── generic_parser.py        # tree-sitter-language-pack syntactic only
│       ├── resolver/
│       │   ├── __init__.py
│       │   └── jedi_resolver.py         # Python calls + imports via Jedi
│       ├── indexer/
│       │   ├── __init__.py
│       │   ├── pipeline.py              # per-file pipeline (parse + resolve)
│       │   └── orchestrator.py          # multiprocessing pool driver
│       └── util/
│           ├── __init__.py
│           ├── hashing.py               # content_hash (normalized sha256)
│           └── git.py                   # read HEAD commit hash
└── tests/
    ├── __init__.py
    ├── conftest.py                      # shared fixtures (tmp dbs, sample srcs)
    ├── fixtures/
    │   ├── tiny_python_repo/            # checked-in sample tree
    │   │   ├── pkg/__init__.py
    │   │   ├── pkg/auth.py
    │   │   ├── pkg/db.py
    │   │   └── main.py
    │   └── snapshots/
    │       └── tiny_python_repo.json    # expected index output
    ├── store/
    │   ├── test_schema.py
    │   ├── test_connection.py
    │   └── test_writes.py
    ├── walker/
    │   └── test_walker.py
    ├── parsers/
    │   ├── test_python_parser.py
    │   └── test_generic_parser.py
    ├── resolver/
    │   └── test_jedi_resolver.py
    ├── indexer/
    │   ├── test_pipeline.py
    │   └── test_orchestrator.py
    ├── util/
    │   ├── test_hashing.py
    │   └── test_git.py
    ├── cli/
    │   └── test_init.py
    └── integration/
        └── test_first_index_e2e.py
```

---

## Task 1: Project scaffolding

**Files:**
- Create: `D:/project_something/pyproject.toml`
- Create: `D:/project_something/.python-version`
- Create: `D:/project_something/README.md`
- Create: `D:/project_something/src/repolens/__init__.py`
- Create: `D:/project_something/src/repolens/__main__.py`
- Create: `D:/project_something/tests/__init__.py`

- [ ] **Step 1.1: Create `pyproject.toml`**

```toml
[project]
name = "repolens"
version = "0.0.1"
description = "Local-first MCP server giving AI agents a token-efficient semantic codebase index."
readme = "README.md"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [{ name = "Aniru" }]
dependencies = [
    "click>=8.1",
    "tree-sitter>=0.21",
    "tree-sitter-language-pack>=0.2.0",
    "jedi>=0.19",
    "pathspec>=0.12",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "ruff>=0.5",
]

[project.scripts]
repolens = "repolens.cli.main:cli"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "N", "RUF"]
ignore = ["E501"]  # line length is enforced by formatter

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers --tb=short"
markers = [
    "integration: end-to-end tests that exercise the full pipeline",
]
```

- [ ] **Step 1.2: Create `.python-version`**

```
3.11
```

- [ ] **Step 1.3: Create `README.md` (stub)**

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** v0 in development. See [docs/specs/2026-05-10-repolens-design.md](docs/specs/2026-05-10-repolens-design.md).

## License

MIT.
```

- [ ] **Step 1.4: Create `src/repolens/__init__.py`**

```python
__version__ = "0.0.1"
```

- [ ] **Step 1.5: Create `src/repolens/__main__.py`**

```python
from repolens.cli.main import cli

if __name__ == "__main__":
    cli()
```

- [ ] **Step 1.6: Create `tests/__init__.py`** (empty file)

- [ ] **Step 1.7: Set up venv and install dev dependencies**

Run from `D:/project_something`:
```bash
python -m venv .venv
. .venv/Scripts/activate    # Windows; on Unix use `source .venv/bin/activate`
pip install -e ".[dev]"
```

Expected: `Successfully installed repolens-0.0.1` plus the dev tools.

- [ ] **Step 1.8: Verify pytest discovery (no tests yet, but no errors)**

Run: `pytest -v`
Expected: `no tests ran in 0.0Xs` — no collection errors.

- [ ] **Step 1.9: Verify ruff is clean**

Run: `ruff check src tests`
Expected: `All checks passed!`

- [ ] **Step 1.10: Commit**

```bash
git add pyproject.toml .python-version README.md src tests
git commit -m "chore: project scaffolding (pyproject, src layout, ruff, pytest)"
```

---

## Task 2: Shared test fixtures

**Files:**
- Create: `D:/project_something/tests/conftest.py`
- Create: `D:/project_something/tests/fixtures/tiny_python_repo/pkg/__init__.py`
- Create: `D:/project_something/tests/fixtures/tiny_python_repo/pkg/auth.py`
- Create: `D:/project_something/tests/fixtures/tiny_python_repo/pkg/db.py`
- Create: `D:/project_something/tests/fixtures/tiny_python_repo/main.py`

The fixture is a tiny package we'll reuse for parser, resolver, indexer, and integration tests. Keep it small but cover: a class with methods, a top-level function with a clear callee chain, an import, a private (`_underscore`) name.

- [ ] **Step 2.1: Create `tests/fixtures/tiny_python_repo/pkg/__init__.py`** (empty file)

- [ ] **Step 2.2: Create `tests/fixtures/tiny_python_repo/pkg/db.py`**

```python
"""Tiny in-memory store used by tests."""

_STORE: dict[str, str] = {}


def get(key: str) -> str | None:
    """Return the stored value for `key` or None."""
    return _STORE.get(key)


def put(key: str, value: str) -> None:
    """Persist `value` under `key`."""
    _STORE[key] = value
```

- [ ] **Step 2.3: Create `tests/fixtures/tiny_python_repo/pkg/auth.py`**

```python
"""Authentication helpers."""
from pkg import db


class User:
    """A minimal user record."""

    def __init__(self, name: str) -> None:
        self.name = name

    def check_password(self, password: str) -> bool:
        """Return True if the stored password matches."""
        stored = db.get(f"pw:{self.name}")
        return stored == password


def authenticate(name: str, password: str) -> bool:
    """Top-level convenience wrapper."""
    user = User(name)
    return user.check_password(password)


def _hash_unused(value: str) -> str:
    """Private helper, kept to test is_public detection."""
    return value[::-1]
```

- [ ] **Step 2.4: Create `tests/fixtures/tiny_python_repo/main.py`**

```python
from pkg.auth import authenticate
from pkg import db


def login_view(name: str, password: str) -> str:
    """Mini login endpoint."""
    if authenticate(name, password):
        return "ok"
    return "denied"


def seed() -> None:
    db.put("pw:alice", "secret")


if __name__ == "__main__":
    seed()
    print(login_view("alice", "secret"))
```

- [ ] **Step 2.5: Create `tests/conftest.py`**

```python
"""Shared pytest fixtures."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"
TINY_REPO = FIXTURES_DIR / "tiny_python_repo"


@pytest.fixture
def tiny_repo_path() -> Path:
    """Filesystem path to the bundled tiny_python_repo fixture."""
    assert TINY_REPO.exists(), f"fixture missing: {TINY_REPO}"
    return TINY_REPO


@pytest.fixture
def memory_db() -> sqlite3.Connection:
    """An empty in-memory SQLite connection for store unit tests."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def tmp_db_path(tmp_path: Path) -> Path:
    """A path where a test can create a fresh on-disk SQLite db."""
    return tmp_path / "test_index.db"
```

- [ ] **Step 2.6: Verify fixture is collectable**

Run: `pytest --collect-only -q`
Expected: still `no tests ran` but no errors. Conftest loads.

- [ ] **Step 2.7: Commit**

```bash
git add tests/conftest.py tests/fixtures/
git commit -m "test: add shared fixtures + tiny_python_repo sample tree"
```

---

## Task 3: Content hashing utility

**Files:**
- Create: `D:/project_something/src/repolens/util/__init__.py`
- Create: `D:/project_something/src/repolens/util/hashing.py`
- Create: `D:/project_something/tests/util/__init__.py`
- Create: `D:/project_something/tests/util/test_hashing.py`

Why: every L1 symbol carries a `content_hash`. The L2 cache in later plans is keyed by this hash. The hash MUST normalize whitespace so that re-formatting alone doesn't invalidate the cache, but MUST be sensitive to any semantic change.

Normalization rules for v1:
- Strip trailing whitespace from each line
- Collapse runs of blank lines to a single blank
- Drop trailing newlines at end of input
- Encode as UTF-8 NFC before hashing

- [ ] **Step 3.1: Create `src/repolens/util/__init__.py`** (empty)

- [ ] **Step 3.2: Create `tests/util/__init__.py`** (empty)

- [ ] **Step 3.3: Write the failing tests**

Create `tests/util/test_hashing.py`:

```python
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
```

- [ ] **Step 3.4: Run tests; confirm they fail**

Run: `pytest tests/util/test_hashing.py -v`
Expected: 5 errors with `ModuleNotFoundError: No module named 'repolens.util.hashing'`.

- [ ] **Step 3.5: Implement the module**

Create `src/repolens/util/hashing.py`:

```python
"""Stable content hashing for source-text fragments."""
from __future__ import annotations

import hashlib
import re
import unicodedata

_BLANK_RUN = re.compile(r"\n{2,}")


def _normalize(source: str) -> str:
    source = unicodedata.normalize("NFC", source)
    lines = [line.rstrip() for line in source.splitlines()]
    joined = "\n".join(lines)
    joined = _BLANK_RUN.sub("\n\n", joined)
    return joined.rstrip("\n")


def content_hash(source: str) -> str:
    """Return a 64-char hex sha256 of `source` with whitespace normalized."""
    return hashlib.sha256(_normalize(source).encode("utf-8")).hexdigest()
```

- [ ] **Step 3.6: Run tests; confirm they pass**

Run: `pytest tests/util/test_hashing.py -v`
Expected: 5 passed.

- [ ] **Step 3.7: Commit**

```bash
git add src/repolens/util/ tests/util/
git commit -m "feat(util): content_hash with whitespace-normalized sha256"
```

---

## Task 4: Git HEAD-commit utility

**Files:**
- Create: `D:/project_something/src/repolens/util/git.py`
- Create: `D:/project_something/tests/util/test_git.py`

Why: every indexed symbol records the `commit_hash` it was extracted at. We don't want to depend on a heavy git library; subprocess is fine.

- [ ] **Step 4.1: Write the failing test**

Create `tests/util/test_git.py`:

```python
import subprocess
from pathlib import Path

import pytest

from repolens.util.git import head_commit_hash


@pytest.fixture
def tmp_git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit",
         "--allow-empty", "-m", "init"],
        cwd=tmp_path, check=True, capture_output=True,
    )
    return tmp_path


def test_head_commit_hash_returns_40_hex(tmp_git_repo: Path):
    h = head_commit_hash(tmp_git_repo)
    assert len(h) == 40
    assert all(c in "0123456789abcdef" for c in h)


def test_head_commit_hash_returns_none_for_non_repo(tmp_path: Path):
    assert head_commit_hash(tmp_path) is None
```

- [ ] **Step 4.2: Run tests; confirm they fail**

Run: `pytest tests/util/test_git.py -v`
Expected: 2 errors / `ModuleNotFoundError`.

- [ ] **Step 4.3: Implement**

Create `src/repolens/util/git.py`:

```python
"""Minimal git interaction (read-only)."""
from __future__ import annotations

import subprocess
from pathlib import Path


def head_commit_hash(repo_path: Path) -> str | None:
    """Return the 40-char SHA of HEAD or None if `repo_path` is not a git repo."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    if len(sha) != 40 or not all(c in "0123456789abcdef" for c in sha):
        return None
    return sha
```

- [ ] **Step 4.4: Run tests; confirm they pass**

Run: `pytest tests/util/test_git.py -v`
Expected: 2 passed.

- [ ] **Step 4.5: Commit**

```bash
git add src/repolens/util/git.py tests/util/test_git.py
git commit -m "feat(util): head_commit_hash via git subprocess"
```

---

## Task 5: SQLite schema constants

**Files:**
- Create: `D:/project_something/src/repolens/store/__init__.py`
- Create: `D:/project_something/src/repolens/store/schema.py`
- Create: `D:/project_something/tests/store/__init__.py`
- Create: `D:/project_something/tests/store/test_schema.py`

This task hardcodes the L1-relevant tables only. L2/L3 tables come in later plans. Schema version starts at `1`.

- [ ] **Step 5.1: Create `src/repolens/store/__init__.py`** (empty)

- [ ] **Step 5.2: Create `tests/store/__init__.py`** (empty)

- [ ] **Step 5.3: Write the failing test**

Create `tests/store/test_schema.py`:

```python
import sqlite3

from repolens.store.schema import SCHEMA_VERSION, SCHEMA_STATEMENTS


def test_schema_version_is_int():
    assert isinstance(SCHEMA_VERSION, int)
    assert SCHEMA_VERSION >= 1


def test_schema_executes_cleanly_on_empty_db(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()


def test_required_tables_exist_after_schema_apply(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert {"meta", "files", "symbols", "calls", "imports", "errors"}.issubset(names)


def test_meta_has_schema_version_row_after_init(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    row = cur.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    assert row is not None
    assert int(row["value"]) == SCHEMA_VERSION
```

- [ ] **Step 5.4: Run tests; confirm they fail**

Run: `pytest tests/store/test_schema.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 5.5: Implement schema**

Create `src/repolens/store/schema.py`:

```python
"""SQLite schema for the L1 structural index.

L2/L3 tables are added in later plans. Bumping SCHEMA_VERSION requires a
migration step in connection.py.
"""
from __future__ import annotations

SCHEMA_VERSION = 1

SCHEMA_STATEMENTS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS files (
        id                   INTEGER PRIMARY KEY,
        path                 TEXT UNIQUE NOT NULL,
        language             TEXT NOT NULL,
        last_modified_commit TEXT NOT NULL,
        deleted              INTEGER NOT NULL DEFAULT 0
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);",
    """
    CREATE TABLE IF NOT EXISTS symbols (
        id              INTEGER PRIMARY KEY,
        file_id         INTEGER NOT NULL REFERENCES files(id),
        name            TEXT NOT NULL,
        qualified_name  TEXT NOT NULL,
        kind            TEXT NOT NULL,
        signature       TEXT,
        byte_start      INTEGER NOT NULL,
        byte_end        INTEGER NOT NULL,
        line_start      INTEGER NOT NULL,
        line_end        INTEGER NOT NULL,
        content_hash    TEXT NOT NULL,
        commit_hash     TEXT NOT NULL,
        is_public       INTEGER NOT NULL DEFAULT 1,
        resolution      TEXT NOT NULL DEFAULT 'full'
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_symbols_name          ON symbols(name);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_qname         ON symbols(qualified_name);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_file          ON symbols(file_id);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_content_hash  ON symbols(content_hash);",
    """
    CREATE TABLE IF NOT EXISTS calls (
        id           INTEGER PRIMARY KEY,
        caller_id    INTEGER NOT NULL REFERENCES symbols(id),
        callee_id    INTEGER REFERENCES symbols(id),
        callee_name  TEXT NOT NULL,
        byte_start   INTEGER NOT NULL,
        byte_end     INTEGER NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_calls_caller       ON calls(caller_id);",
    "CREATE INDEX IF NOT EXISTS idx_calls_callee       ON calls(callee_id);",
    "CREATE INDEX IF NOT EXISTS idx_calls_callee_name  ON calls(callee_name);",
    """
    CREATE TABLE IF NOT EXISTS imports (
        id             INTEGER PRIMARY KEY,
        file_id        INTEGER NOT NULL REFERENCES files(id),
        module         TEXT NOT NULL,
        imported_name  TEXT,
        alias          TEXT
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_imports_file    ON imports(file_id);",
    "CREATE INDEX IF NOT EXISTS idx_imports_module  ON imports(module);",
    """
    CREATE TABLE IF NOT EXISTS errors (
        id           INTEGER PRIMARY KEY,
        occurred_at  INTEGER NOT NULL,
        file_path    TEXT,
        error_type   TEXT NOT NULL,
        message      TEXT NOT NULL,
        traceback    TEXT
    );
    """,
    f"INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '{SCHEMA_VERSION}');",
]
```

- [ ] **Step 5.6: Run tests; confirm they pass**

Run: `pytest tests/store/test_schema.py -v`
Expected: 4 passed.

- [ ] **Step 5.7: Commit**

```bash
git add src/repolens/store/__init__.py src/repolens/store/schema.py tests/store/
git commit -m "feat(store): L1 schema constants (meta, files, symbols, calls, imports, errors)"
```

---

## Task 6: Store connection + migration check

**Files:**
- Create: `D:/project_something/src/repolens/store/connection.py`
- Create: `D:/project_something/tests/store/test_connection.py`

Goal: `open_store(path) -> sqlite3.Connection` that creates the file if missing, applies schema, enables WAL mode, and refuses to open a db with a future schema version (graceful error).

- [ ] **Step 6.1: Write the failing tests**

Create `tests/store/test_connection.py`:

```python
import sqlite3
from pathlib import Path

import pytest

from repolens.store.connection import (
    SchemaTooNewError,
    open_store,
)
from repolens.store.schema import SCHEMA_VERSION


def test_open_creates_db_file(tmp_db_path: Path):
    assert not tmp_db_path.exists()
    conn = open_store(tmp_db_path)
    try:
        assert tmp_db_path.exists()
    finally:
        conn.close()


def test_open_applies_schema(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        rows = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchall()
        assert len(rows) == 1
        assert int(rows[0]["value"]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_open_is_idempotent(tmp_db_path: Path):
    open_store(tmp_db_path).close()
    conn2 = open_store(tmp_db_path)
    try:
        rows = conn2.execute("SELECT value FROM meta WHERE key='schema_version'").fetchall()
        assert int(rows[0]["value"]) == SCHEMA_VERSION
    finally:
        conn2.close()


def test_open_enables_wal(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        conn.close()


def test_open_rejects_future_schema_version(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='schema_version'",
        (str(SCHEMA_VERSION + 99),),
    )
    conn.commit()
    conn.close()

    with pytest.raises(SchemaTooNewError):
        open_store(tmp_db_path)


def test_row_factory_is_row(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        assert conn.row_factory is sqlite3.Row
    finally:
        conn.close()
```

- [ ] **Step 6.2: Run tests; confirm they fail**

Run: `pytest tests/store/test_connection.py -v`
Expected: 6 errors / `ModuleNotFoundError`.

- [ ] **Step 6.3: Implement connection module**

Create `src/repolens/store/connection.py`:

```python
"""Open + migrate the SQLite store."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.store.schema import SCHEMA_STATEMENTS, SCHEMA_VERSION


class SchemaTooNewError(RuntimeError):
    """Raised when the on-disk schema_version is newer than this binary supports."""


def open_store(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite store at `path`.

    - Creates parent dir if missing.
    - Applies schema on first open.
    - Enables WAL journaling.
    - Sets row_factory to sqlite3.Row.
    - Raises SchemaTooNewError if the on-disk schema_version > SCHEMA_VERSION.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")

    if is_new:
        cur = conn.cursor()
        for stmt in SCHEMA_STATEMENTS:
            cur.executescript(stmt)
        conn.commit()
        return conn

    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    on_disk = int(row["value"]) if row else 0
    if on_disk > SCHEMA_VERSION:
        conn.close()
        raise SchemaTooNewError(
            f"index.db schema_version={on_disk} > supported {SCHEMA_VERSION}; upgrade repolens."
        )
    if on_disk < SCHEMA_VERSION:
        # No real migrations exist yet; for now reject (future plans add migrators).
        conn.close()
        raise SchemaTooNewError(
            f"index.db schema_version={on_disk} < {SCHEMA_VERSION}; run 'repolens reindex --rebuild'."
        )
    return conn
```

- [ ] **Step 6.4: Run tests; confirm they pass**

Run: `pytest tests/store/test_connection.py -v`
Expected: 6 passed.

- [ ] **Step 6.5: Commit**

```bash
git add src/repolens/store/connection.py tests/store/test_connection.py
git commit -m "feat(store): open_store with WAL + schema-version guard"
```

---

## Task 7: Bulk write helpers

**Files:**
- Create: `D:/project_something/src/repolens/store/writes.py`
- Create: `D:/project_something/tests/store/test_writes.py`

Why a separate module: Task 14's orchestrator does many inserts in one transaction. Centralizing them keeps SQL out of the indexer.

- [ ] **Step 7.1: Write the failing tests**

Create `tests/store/test_writes.py`:

```python
from pathlib import Path

from repolens.store.connection import open_store
from repolens.store.writes import (
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
)


def test_insert_file_returns_id(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="pkg/auth.py", language="python", commit_hash="a" * 40)
        assert isinstance(fid, int) and fid > 0
        row = conn.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
        assert row["path"] == "pkg/auth.py"
        assert row["language"] == "python"
    finally:
        conn.close()


def test_insert_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        sid = insert_symbol(
            conn,
            file_id=fid,
            name="foo",
            qualified_name="x.foo",
            kind="function",
            signature="foo() -> int",
            byte_start=0,
            byte_end=20,
            line_start=1,
            line_end=2,
            content_hash="c" * 64,
            commit_hash="b" * 40,
            is_public=True,
            resolution="full",
        )
        assert isinstance(sid, int)
        row = conn.execute("SELECT * FROM symbols WHERE id=?", (sid,)).fetchone()
        assert row["qualified_name"] == "x.foo"
        assert row["is_public"] == 1
    finally:
        conn.close()


def test_insert_call_with_unresolved_callee(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        sid = insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None, byte_start=0, byte_end=10,
            line_start=1, line_end=1, content_hash="d" * 64, commit_hash="b" * 40,
            is_public=True, resolution="full",
        )
        cid = insert_call(
            conn, caller_id=sid, callee_id=None, callee_name="bar",
            byte_start=5, byte_end=8,
        )
        assert isinstance(cid, int)
        row = conn.execute("SELECT * FROM calls WHERE id=?", (cid,)).fetchone()
        assert row["callee_id"] is None
        assert row["callee_name"] == "bar"
    finally:
        conn.close()


def test_insert_import(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="b" * 40)
        iid = insert_import(conn, file_id=fid, module="os", imported_name="path", alias=None)
        row = conn.execute("SELECT * FROM imports WHERE id=?", (iid,)).fetchone()
        assert row["module"] == "os"
        assert row["imported_name"] == "path"
    finally:
        conn.close()


def test_set_meta_upserts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        set_meta(conn, "last_indexed_commit", "abc")
        set_meta(conn, "last_indexed_commit", "def")
        row = conn.execute("SELECT value FROM meta WHERE key='last_indexed_commit'").fetchone()
        assert row["value"] == "def"
    finally:
        conn.close()
```

- [ ] **Step 7.2: Run tests; confirm they fail**

Run: `pytest tests/store/test_writes.py -v`
Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 7.3: Implement writes module**

Create `src/repolens/store/writes.py`:

```python
"""Insert/upsert helpers for the L1 index."""
from __future__ import annotations

import sqlite3


def insert_file(
    conn: sqlite3.Connection,
    *,
    path: str,
    language: str,
    commit_hash: str,
) -> int:
    cur = conn.execute(
        "INSERT INTO files (path, language, last_modified_commit) VALUES (?, ?, ?)",
        (path, language, commit_hash),
    )
    return cur.lastrowid


def insert_symbol(
    conn: sqlite3.Connection,
    *,
    file_id: int,
    name: str,
    qualified_name: str,
    kind: str,
    signature: str | None,
    byte_start: int,
    byte_end: int,
    line_start: int,
    line_end: int,
    content_hash: str,
    commit_hash: str,
    is_public: bool,
    resolution: str,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO symbols (
            file_id, name, qualified_name, kind, signature,
            byte_start, byte_end, line_start, line_end,
            content_hash, commit_hash, is_public, resolution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            file_id, name, qualified_name, kind, signature,
            byte_start, byte_end, line_start, line_end,
            content_hash, commit_hash, 1 if is_public else 0, resolution,
        ),
    )
    return cur.lastrowid


def insert_call(
    conn: sqlite3.Connection,
    *,
    caller_id: int,
    callee_id: int | None,
    callee_name: str,
    byte_start: int,
    byte_end: int,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO calls (caller_id, callee_id, callee_name, byte_start, byte_end)
        VALUES (?, ?, ?, ?, ?)
        """,
        (caller_id, callee_id, callee_name, byte_start, byte_end),
    )
    return cur.lastrowid


def insert_import(
    conn: sqlite3.Connection,
    *,
    file_id: int,
    module: str,
    imported_name: str | None,
    alias: str | None,
) -> int:
    cur = conn.execute(
        "INSERT INTO imports (file_id, module, imported_name, alias) VALUES (?, ?, ?, ?)",
        (file_id, module, imported_name, alias),
    )
    return cur.lastrowid


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
```

- [ ] **Step 7.4: Run tests; confirm they pass**

Run: `pytest tests/store/test_writes.py -v`
Expected: 5 passed.

- [ ] **Step 7.5: Commit**

```bash
git add src/repolens/store/writes.py tests/store/test_writes.py
git commit -m "feat(store): bulk write helpers (insert_file/symbol/call/import, set_meta)"
```

---

## Task 8: File walker

**Files:**
- Create: `D:/project_something/src/repolens/walker/__init__.py`
- Create: `D:/project_something/src/repolens/walker/walker.py`
- Create: `D:/project_something/tests/walker/__init__.py`
- Create: `D:/project_something/tests/walker/test_walker.py`

The walker yields `(absolute_path, language)` tuples. It honors `.gitignore` (via pathspec) and `.repolensignore` if present, and ALWAYS skips `.git/`, `.repolens/`, `__pycache__/`, `node_modules/`, `.venv/`, `venv/`.

For v1, language detection is by extension only:
- `.py` → `python`
- `.ts`, `.tsx` → `typescript`
- `.js`, `.jsx` → `javascript`
- `.go` → `go`
- `.rs` → `rust`
- `.java` → `java`
- everything else → not yielded

- [ ] **Step 8.1: Create `src/repolens/walker/__init__.py`** (empty)

- [ ] **Step 8.2: Create `tests/walker/__init__.py`** (empty)

- [ ] **Step 8.3: Write the failing tests**

Create `tests/walker/test_walker.py`:

```python
from pathlib import Path

from repolens.walker.walker import walk_repo


def _make(repo: Path, rel: str, content: str = "") -> Path:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def test_yields_python_files(tmp_path: Path):
    _make(tmp_path, "a.py", "x = 1")
    _make(tmp_path, "pkg/b.py", "y = 2")

    found = sorted((str(p.relative_to(tmp_path)).replace("\\", "/"), lang)
                   for p, lang in walk_repo(tmp_path))
    assert found == [("a.py", "python"), ("pkg/b.py", "python")]


def test_skips_unsupported_extensions(tmp_path: Path):
    _make(tmp_path, "a.py", "")
    _make(tmp_path, "README.md", "")
    _make(tmp_path, "img.png", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["a.py"]


def test_always_skips_dot_git(tmp_path: Path):
    _make(tmp_path, ".git/config", "")
    _make(tmp_path, ".git/objects/aa/bb.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_always_skips_pycache_and_venv(tmp_path: Path):
    _make(tmp_path, "__pycache__/junk.py", "")
    _make(tmp_path, ".venv/lib/x.py", "")
    _make(tmp_path, "node_modules/pkg/index.js", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_respects_gitignore(tmp_path: Path):
    _make(tmp_path, ".gitignore", "secret/\n*.tmp.py\n")
    _make(tmp_path, "secret/hidden.py", "")
    _make(tmp_path, "scratch.tmp.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_respects_repolensignore(tmp_path: Path):
    _make(tmp_path, ".repolensignore", "ignored.py\n")
    _make(tmp_path, "ignored.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_detects_multiple_languages(tmp_path: Path):
    _make(tmp_path, "a.py", "")
    _make(tmp_path, "b.ts", "")
    _make(tmp_path, "c.go", "")

    found = sorted({lang for _, lang in walk_repo(tmp_path)})
    assert found == ["go", "python", "typescript"]
```

- [ ] **Step 8.4: Run tests; confirm they fail**

Run: `pytest tests/walker/test_walker.py -v`
Expected: 7 errors / `ModuleNotFoundError`.

- [ ] **Step 8.5: Implement walker**

Create `src/repolens/walker/walker.py`:

```python
"""Walk a repo, yielding (path, language) for indexable files."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pathspec

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
}

ALWAYS_SKIP_DIRS: frozenset[str] = frozenset(
    {".git", ".repolens", "__pycache__", "node_modules", ".venv", "venv", ".tox", ".mypy_cache",
     ".pytest_cache", ".ruff_cache", "dist", "build"}
)


def _load_ignore_spec(repo: Path) -> pathspec.PathSpec:
    patterns: list[str] = []
    for fname in (".gitignore", ".repolensignore"):
        f = repo / fname
        if f.exists():
            patterns.extend(f.read_text(encoding="utf-8", errors="replace").splitlines())
    return pathspec.PathSpec.from_lines("gitwildmatch", patterns)


def walk_repo(repo: Path) -> Iterator[tuple[Path, str]]:
    """Yield (absolute_path, language) for every indexable file under `repo`."""
    spec = _load_ignore_spec(repo)

    def _walk(current: Path) -> Iterator[tuple[Path, str]]:
        for entry in sorted(current.iterdir()):
            if entry.is_dir():
                if entry.name in ALWAYS_SKIP_DIRS:
                    continue
                rel = entry.relative_to(repo).as_posix() + "/"
                if spec.match_file(rel):
                    continue
                yield from _walk(entry)
            elif entry.is_file():
                rel = entry.relative_to(repo).as_posix()
                if spec.match_file(rel):
                    continue
                lang = EXTENSION_TO_LANGUAGE.get(entry.suffix.lower())
                if lang is None:
                    continue
                yield entry, lang

    yield from _walk(repo)
```

- [ ] **Step 8.6: Run tests; confirm they pass**

Run: `pytest tests/walker/test_walker.py -v`
Expected: 7 passed.

- [ ] **Step 8.7: Commit**

```bash
git add src/repolens/walker/ tests/walker/
git commit -m "feat(walker): file enumeration with gitignore + repolensignore"
```

---

## Task 9: Parser dataclasses

**Files:**
- Create: `D:/project_something/src/repolens/parsers/__init__.py`
- Create: `D:/project_something/src/repolens/parsers/base.py`

Define the records every parser produces. These flow through the pipeline into the store.

- [ ] **Step 9.1: Create `src/repolens/parsers/__init__.py`** (empty)

- [ ] **Step 9.2: Create `src/repolens/parsers/base.py`**

```python
"""Parser-output dataclasses shared across language backends."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Symbol:
    name: str
    qualified_name: str
    kind: str  # function | class | method | async_function | property | module
    signature: str | None
    byte_start: int
    byte_end: int
    line_start: int
    line_end: int
    content_hash: str
    is_public: bool


@dataclass(frozen=True)
class CallEdge:
    """A call originating inside `caller_qname`. callee_qname may be None if unresolved."""
    caller_qname: str
    callee_name: str
    callee_qname: str | None
    byte_start: int
    byte_end: int


@dataclass(frozen=True)
class ImportEdge:
    module: str
    imported_name: str | None
    alias: str | None


@dataclass(frozen=True)
class ParseResult:
    path: str  # repo-relative posix path
    language: str
    symbols: list[Symbol] = field(default_factory=list)
    calls: list[CallEdge] = field(default_factory=list)
    imports: list[ImportEdge] = field(default_factory=list)
    error: str | None = None  # populated when parsing failed; symbols/calls empty
```

- [ ] **Step 9.3: Verify imports**

Run: `python -c "from repolens.parsers.base import Symbol, CallEdge, ImportEdge, ParseResult; print('ok')"`
Expected: `ok`

- [ ] **Step 9.4: Commit**

```bash
git add src/repolens/parsers/__init__.py src/repolens/parsers/base.py
git commit -m "feat(parsers): Symbol/CallEdge/ImportEdge/ParseResult dataclasses"
```

---

## Task 10: Tree-sitter setup helper

**Files:**
- Create: `D:/project_something/src/repolens/parsers/tree_sitter_setup.py`

Why a separate file: language packs are imported lazily — loading every language at import time slows test suite.

- [ ] **Step 10.1: Implement**

Create `src/repolens/parsers/tree_sitter_setup.py`:

```python
"""Lazy tree-sitter parser construction."""
from __future__ import annotations

from functools import lru_cache

import tree_sitter
from tree_sitter_language_pack import get_language

# Maps the walker's language strings to tree-sitter-language-pack names.
TS_LANG_NAMES: dict[str, str] = {
    "python": "python",
    "typescript": "typescript",
    "javascript": "javascript",
    "go": "go",
    "rust": "rust",
    "java": "java",
}


@lru_cache(maxsize=None)
def get_parser(language: str) -> tree_sitter.Parser:
    """Return a cached tree_sitter.Parser configured for `language`."""
    if language not in TS_LANG_NAMES:
        raise ValueError(f"unsupported language: {language}")
    lang = get_language(TS_LANG_NAMES[language])
    parser = tree_sitter.Parser(lang)
    return parser
```

- [ ] **Step 10.2: Smoke-test interactively**

Run: `python -c "from repolens.parsers.tree_sitter_setup import get_parser; p = get_parser('python'); t = p.parse(b'x = 1'); print(t.root_node.sexp()[:40])"`
Expected: prints something starting with `(module (expression_statement ...`

- [ ] **Step 10.3: Commit**

```bash
git add src/repolens/parsers/tree_sitter_setup.py
git commit -m "feat(parsers): lazy tree-sitter parser cache via language-pack"
```

---

## Task 11: Python parser (symbols)

**Files:**
- Create: `D:/project_something/src/repolens/parsers/python_parser.py`
- Create: `D:/project_something/tests/parsers/__init__.py`
- Create: `D:/project_something/tests/parsers/test_python_parser.py`

The Python parser extracts:
- Top-level functions (sync + async)
- Classes
- Methods inside classes (depth-1 only; nested classes are out of scope for v1)
- Module-level imports (handled by Jedi later but we extract syntactic ones here for parity)

Signature is the function's def line minus body. `is_public` = name does not start with `_` AND no enclosing class starts with `_`. `qualified_name` is `<module_dotted>.<class?>.<name>`.

- [ ] **Step 11.1: Create `tests/parsers/__init__.py`** (empty)

- [ ] **Step 11.2: Write the failing tests**

Create `tests/parsers/test_python_parser.py`:

```python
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
    # Dunder method is conventionally public on a public class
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
    # tree-sitter recovers; we surface a partial result.
    # Either error is set, or we get zero symbols. Both are acceptable.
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
```

- [ ] **Step 11.3: Run tests; confirm they fail**

Run: `pytest tests/parsers/test_python_parser.py -v`
Expected: 10 errors / `ModuleNotFoundError`.

- [ ] **Step 11.4: Implement**

Create `src/repolens/parsers/python_parser.py`:

```python
"""Python symbol extraction via tree-sitter (no semantics — that's the resolver)."""
from __future__ import annotations

import tree_sitter

from repolens.parsers.base import ImportEdge, ParseResult, Symbol
from repolens.parsers.tree_sitter_setup import get_parser
from repolens.util.hashing import content_hash


def _is_public(name: str) -> bool:
    if name.startswith("__") and name.endswith("__"):
        return True  # dunder is public on a public container
    return not name.startswith("_")


def _signature(node: tree_sitter.Node, source: bytes) -> str:
    """Return the def/class line up to the colon, source-extracted."""
    # `name` of node.children[2] is identifiers; we just slice from start to the
    # first colon at depth 0. For def/class, that's effectively the header line.
    src = source[node.start_byte: node.end_byte]
    # Find the FIRST colon at top-level paren depth 0.
    depth = 0
    for i, b in enumerate(src):
        c = bytes([b])
        if c == b"(":
            depth += 1
        elif c == b")":
            depth -= 1
        elif c == b":" and depth == 0:
            return src[:i].decode("utf-8", errors="replace").strip()
    return src.decode("utf-8", errors="replace").splitlines()[0].strip()


def _node_text(node: tree_sitter.Node, source: bytes) -> str:
    return source[node.start_byte: node.end_byte].decode("utf-8", errors="replace")


def _make_symbol(
    *,
    node: tree_sitter.Node,
    name: str,
    qualified_name: str,
    kind: str,
    source: bytes,
    is_public: bool,
) -> Symbol:
    body_text = _node_text(node, source)
    return Symbol(
        name=name,
        qualified_name=qualified_name,
        kind=kind,
        signature=_signature(node, source),
        byte_start=node.start_byte,
        byte_end=node.end_byte,
        line_start=node.start_point[0] + 1,
        line_end=node.end_point[0] + 1,
        content_hash=content_hash(body_text),
        is_public=is_public,
    )


def _identifier_name(parent: tree_sitter.Node) -> str | None:
    for child in parent.children:
        if child.type == "identifier":
            return child.text.decode("utf-8", errors="replace")
    return None


def _walk_module(
    root: tree_sitter.Node,
    source: bytes,
    module_dotted: str,
    container_public: bool,
) -> tuple[list[Symbol], list[ImportEdge]]:
    symbols: list[Symbol] = []
    imports: list[ImportEdge] = []
    for child in root.children:
        if child.type in ("function_definition", "decorated_definition"):
            target = child if child.type == "function_definition" else _decorated_target(child)
            if target is None:
                continue
            if target.type == "class_definition":
                class_name = _identifier_name(target)
                if class_name is None:
                    continue
                class_public = container_public and _is_public(class_name)
                symbols.append(_make_symbol(
                    node=target, name=class_name,
                    qualified_name=f"{module_dotted}.{class_name}",
                    kind="class", source=source, is_public=class_public,
                ))
                symbols.extend(_walk_class(target, source, module_dotted, class_name, class_public))
                continue
            name = _identifier_name(target)
            if name is None:
                continue
            kind = "async_function" if _is_async(target) else "function"
            public = container_public and _is_public(name)
            symbols.append(_make_symbol(
                node=target, name=name,
                qualified_name=f"{module_dotted}.{name}",
                kind=kind, source=source, is_public=public,
            ))
        elif child.type == "class_definition":
            name = _identifier_name(child)
            if name is None:
                continue
            class_public = container_public and _is_public(name)
            symbols.append(_make_symbol(
                node=child, name=name,
                qualified_name=f"{module_dotted}.{name}",
                kind="class", source=source, is_public=class_public,
            ))
            symbols.extend(_walk_class(child, source, module_dotted, name, class_public))
        elif child.type == "import_statement":
            imports.extend(_parse_import_statement(child, source))
        elif child.type == "import_from_statement":
            imports.extend(_parse_from_import(child, source))
    return symbols, imports


def _decorated_target(decorated: tree_sitter.Node) -> tree_sitter.Node | None:
    for c in decorated.children:
        if c.type in ("function_definition", "class_definition"):
            return c
    return None


def _is_async(func_node: tree_sitter.Node) -> bool:
    # Tree-sitter-python represents `async def` by an `async` keyword child.
    for c in func_node.children:
        if c.type == "async":
            return True
    return False


def _walk_class(
    class_node: tree_sitter.Node,
    source: bytes,
    module_dotted: str,
    class_name: str,
    container_public: bool,
) -> list[Symbol]:
    symbols: list[Symbol] = []
    body = next((c for c in class_node.children if c.type == "block"), None)
    if body is None:
        return symbols
    for child in body.children:
        target = None
        if child.type == "function_definition":
            target = child
        elif child.type == "decorated_definition":
            target = _decorated_target(child)
        if target is None or target.type != "function_definition":
            continue
        name = _identifier_name(target)
        if name is None:
            continue
        kind = "async_function" if _is_async(target) else "method"
        public = container_public and _is_public(name)
        symbols.append(_make_symbol(
            node=target, name=name,
            qualified_name=f"{module_dotted}.{class_name}.{name}",
            kind=kind, source=source, is_public=public,
        ))
    return symbols


def _parse_import_statement(node: tree_sitter.Node, source: bytes) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    for c in node.children:
        if c.type == "dotted_name":
            edges.append(ImportEdge(module=_node_text(c, source), imported_name=None, alias=None))
        elif c.type == "aliased_import":
            module = None
            alias = None
            for cc in c.children:
                if cc.type == "dotted_name":
                    module = _node_text(cc, source)
                elif cc.type == "identifier":
                    alias = _node_text(cc, source)
            if module:
                edges.append(ImportEdge(module=module, imported_name=None, alias=alias))
    return edges


def _parse_from_import(node: tree_sitter.Node, source: bytes) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    module: str | None = None
    saw_module = False
    for c in node.children:
        if not saw_module and c.type in ("dotted_name", "relative_import"):
            module = _node_text(c, source)
            saw_module = True
            continue
        if c.type == "dotted_name" and saw_module:
            edges.append(ImportEdge(module=module or "", imported_name=_node_text(c, source), alias=None))
        elif c.type == "aliased_import" and saw_module:
            imported = None
            alias = None
            for cc in c.children:
                if cc.type == "dotted_name":
                    imported = _node_text(cc, source)
                elif cc.type == "identifier":
                    alias = _node_text(cc, source)
            if imported:
                edges.append(ImportEdge(module=module or "", imported_name=imported, alias=alias))
    return edges


def parse_python(path: str, source: bytes, *, module_dotted: str) -> ParseResult:
    """Parse Python `source` and return symbols + imports for `path`."""
    parser = get_parser("python")
    try:
        tree = parser.parse(source)
    except Exception as e:  # noqa: BLE001 — surface as result, do not raise
        return ParseResult(path=path, language="python", error=str(e))

    symbols, imports = _walk_module(tree.root_node, source, module_dotted, container_public=True)
    return ParseResult(path=path, language="python", symbols=symbols, imports=imports)
```

- [ ] **Step 11.5: Run tests; confirm they pass**

Run: `pytest tests/parsers/test_python_parser.py -v`
Expected: 10 passed. (If `test_malformed_source_returns_error` fails because tree-sitter happily produced 0 symbols, that's still acceptable per the assertion.)

- [ ] **Step 11.6: Commit**

```bash
git add src/repolens/parsers/python_parser.py tests/parsers/test_python_parser.py
git commit -m "feat(parsers): Python tree-sitter symbol + import extraction"
```

---

## Task 12: Generic (non-Python) parser

**Files:**
- Create: `D:/project_something/src/repolens/parsers/generic_parser.py`
- Create: `D:/project_something/tests/parsers/test_generic_parser.py`

For non-Python languages we only do a syntactic surface pass: top-level function/method/class names, no semantic resolution, `is_public` always True, qualified_name = `<file_path_no_ext_dotted>.<name>`. Calls are NOT extracted (deep semantic is Python-only in v1).

We use a per-language node-type map.

- [ ] **Step 12.1: Write the failing test**

Create `tests/parsers/test_generic_parser.py`:

```python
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
```

- [ ] **Step 12.2: Run tests; confirm they fail**

Run: `pytest tests/parsers/test_generic_parser.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 12.3: Implement**

Create `src/repolens/parsers/generic_parser.py`:

```python
"""Syntactic-only multi-language parser (Python is handled by python_parser)."""
from __future__ import annotations

import tree_sitter

from repolens.parsers.base import ParseResult, Symbol
from repolens.parsers.tree_sitter_setup import get_parser
from repolens.util.hashing import content_hash

# Per-language: which node types contain a callable definition, and which child
# field name carries the identifier.
LANG_DEF_NODES: dict[str, list[tuple[str, str, str]]] = {
    # (node_type, name_field, kind)
    "typescript": [
        ("function_declaration", "name", "function"),
        ("method_definition", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
    "javascript": [
        ("function_declaration", "name", "function"),
        ("method_definition", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
    "go": [
        ("function_declaration", "name", "function"),
        ("method_declaration", "name", "method"),
        ("type_declaration", "name", "class"),
    ],
    "rust": [
        ("function_item", "name", "function"),
        ("impl_item", "type", "class"),
        ("struct_item", "name", "class"),
    ],
    "java": [
        ("method_declaration", "name", "method"),
        ("class_declaration", "name", "class"),
    ],
}


def _module_dotted_for(path: str) -> str:
    no_ext = path.rsplit(".", 1)[0]
    return no_ext.replace("/", ".").replace("\\", ".")


def _walk(
    node: tree_sitter.Node,
    source: bytes,
    rules: list[tuple[str, str, str]],
    module_dotted: str,
    out: list[Symbol],
) -> None:
    for child in node.children:
        for node_type, name_field, kind in rules:
            if child.type == node_type:
                name_node = child.child_by_field_name(name_field)
                if name_node is None:
                    continue
                name = source[name_node.start_byte: name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                body_text = source[child.start_byte: child.end_byte].decode(
                    "utf-8", errors="replace"
                )
                out.append(Symbol(
                    name=name,
                    qualified_name=f"{module_dotted}.{name}",
                    kind=kind,
                    signature=None,
                    byte_start=child.start_byte,
                    byte_end=child.end_byte,
                    line_start=child.start_point[0] + 1,
                    line_end=child.end_point[0] + 1,
                    content_hash=content_hash(body_text),
                    is_public=True,
                ))
                break
        # Always recurse — methods inside classes, etc.
        _walk(child, source, rules, module_dotted, out)


def parse_generic(path: str, source: bytes, *, language: str) -> ParseResult:
    rules = LANG_DEF_NODES.get(language)
    if rules is None:
        return ParseResult(path=path, language=language, error=f"no rules for {language}")
    parser = get_parser(language)
    try:
        tree = parser.parse(source)
    except Exception as e:  # noqa: BLE001
        return ParseResult(path=path, language=language, error=str(e))
    out: list[Symbol] = []
    _walk(tree.root_node, source, rules, _module_dotted_for(path), out)
    return ParseResult(path=path, language=language, symbols=out)
```

- [ ] **Step 12.4: Run tests; confirm they pass**

Run: `pytest tests/parsers/test_generic_parser.py -v`
Expected: 4 passed.

- [ ] **Step 12.5: Commit**

```bash
git add src/repolens/parsers/generic_parser.py tests/parsers/test_generic_parser.py
git commit -m "feat(parsers): syntactic-only multi-language parser via tree-sitter"
```

---

## Task 13: Jedi resolver

**Files:**
- Create: `D:/project_something/src/repolens/resolver/__init__.py`
- Create: `D:/project_something/src/repolens/resolver/jedi_resolver.py`
- Create: `D:/project_something/tests/resolver/__init__.py`
- Create: `D:/project_something/tests/resolver/test_jedi_resolver.py`

For each Python file, given its `Symbol` list, the resolver returns:
- `CallEdge` records — every call site inside each symbol's body, with `callee_qname` resolved via Jedi when possible.
- Module-level imports as `ImportEdge` records (Jedi gives us these resolved).

Jedi requires a `Project` rooted at the repo so cross-file resolution works.

- [ ] **Step 13.1: Create `src/repolens/resolver/__init__.py`** (empty)

- [ ] **Step 13.2: Create `tests/resolver/__init__.py`** (empty)

- [ ] **Step 13.3: Write the failing tests**

Create `tests/resolver/test_jedi_resolver.py`:

```python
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
    # `login_view` calls `authenticate`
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
    # `authenticate` calls `User(...)` and `.check_password(...)`
    callee_names = {e.callee_name for e in edges if e.caller_qname == "pkg.auth.authenticate"}
    assert {"User", "check_password"}.issubset(callee_names)


def test_unresolved_call_keeps_name_only(tiny_repo_path: Path):
    src = b"def foo():\n    bar_that_does_not_exist()\n"
    parsed = parse_python("z.py", src, module_dotted="z")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="z.py",
                          source=src, symbols=parsed.symbols)
    # The name is captured even though it can't be resolved.
    assert any(e.callee_name == "bar_that_does_not_exist" for e in edges)


def test_handles_jedi_failure_gracefully(tiny_repo_path: Path):
    # Source with a syntax error: Jedi should not raise; we should get [] cleanly.
    src = b"def foo(:\n    pass\n"
    parsed = parse_python("z.py", src, module_dotted="z")
    edges = resolve_python(repo_root=tiny_repo_path, file_rel_path="z.py",
                          source=src, symbols=parsed.symbols)
    assert edges == [] or all(e.callee_qname is None for e in edges)
```

- [ ] **Step 13.4: Run tests; confirm they fail**

Run: `pytest tests/resolver/test_jedi_resolver.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 13.5: Implement resolver**

Create `src/repolens/resolver/jedi_resolver.py`:

```python
"""Jedi-backed semantic resolution for Python: calls + qualified names."""
from __future__ import annotations

from pathlib import Path

import jedi

from repolens.parsers.base import CallEdge, Symbol


def _qualify(definition: jedi.api.classes.BaseName) -> str | None:
    """Best-effort fully-qualified name for a Jedi Definition."""
    parts: list[str] = []
    if definition.module_name:
        parts.append(definition.module_name)
    full = definition.full_name
    if full:
        return full
    if definition.name:
        parts.append(definition.name)
    return ".".join(parts) if parts else None


def _containing_symbol(symbols: list[Symbol], offset: int) -> Symbol | None:
    """Find the smallest symbol whose byte range contains `offset`."""
    best: Symbol | None = None
    for s in symbols:
        if s.byte_start <= offset < s.byte_end:
            if best is None or (s.byte_end - s.byte_start) < (best.byte_end - best.byte_start):
                best = s
    return best


def resolve_python(
    *,
    repo_root: Path,
    file_rel_path: str,
    source: bytes,
    symbols: list[Symbol],
) -> list[CallEdge]:
    """Return CallEdges for every function-call expression within any symbol body."""
    try:
        project = jedi.Project(path=str(repo_root))
        script = jedi.Script(code=source.decode("utf-8", errors="replace"),
                             path=str(repo_root / file_rel_path),
                             project=project)
    except Exception:  # noqa: BLE001
        return []

    edges: list[CallEdge] = []
    # Jedi exposes call references via `script.get_references()` per name; instead
    # we walk the parsed module and look at every `Name` that's followed by `(`.
    try:
        names = script.get_names(all_scopes=True, definitions=False, references=True)
    except Exception:  # noqa: BLE001
        return []

    for name in names:
        # We only want references that are calls. Jedi marks callable references
        # with `is_definition() is False`. We further filter by inspecting source.
        if name.is_definition():
            continue
        # Compute byte offset of this reference.
        try:
            line, col = name.line, name.column
        except Exception:  # noqa: BLE001
            continue
        offset = _offset_for(source, line, col)
        if offset is None:
            continue
        # Heuristic: this is a call iff the next non-whitespace char is `(`.
        next_idx = offset + len(name.name)
        rest = source[next_idx: next_idx + 8]
        stripped = rest.lstrip(b" \t")
        if not stripped.startswith(b"("):
            continue

        container = _containing_symbol(symbols, offset)
        if container is None:
            continue

        callee_qname: str | None = None
        try:
            defs = name.goto(follow_imports=True, follow_builtin_imports=False)
            if defs:
                callee_qname = _qualify(defs[0])
        except Exception:  # noqa: BLE001
            callee_qname = None

        edges.append(CallEdge(
            caller_qname=container.qualified_name,
            callee_name=name.name,
            callee_qname=callee_qname,
            byte_start=offset,
            byte_end=next_idx,
        ))
    return edges


def _offset_for(source: bytes, line: int, column: int) -> int | None:
    """Convert (1-based line, 0-based col) to a byte offset, or None on failure."""
    pos = 0
    current_line = 1
    while current_line < line:
        nl = source.find(b"\n", pos)
        if nl == -1:
            return None
        pos = nl + 1
        current_line += 1
    return pos + column
```

- [ ] **Step 13.6: Run tests; confirm they pass**

Run: `pytest tests/resolver/test_jedi_resolver.py -v`
Expected: 4 passed. (If a single assertion fails because Jedi's qualification differs slightly, accept names that *end with* the expected qname — already done in the test.)

- [ ] **Step 13.7: Commit**

```bash
git add src/repolens/resolver/ tests/resolver/
git commit -m "feat(resolver): Jedi-backed call-edge resolution for Python"
```

---

## Task 14: Per-file pipeline

**Files:**
- Create: `D:/project_something/src/repolens/indexer/__init__.py`
- Create: `D:/project_something/src/repolens/indexer/pipeline.py`
- Create: `D:/project_something/tests/indexer/__init__.py`
- Create: `D:/project_something/tests/indexer/test_pipeline.py`

The pipeline consumes one `(absolute_path, language)` and produces a `ParseResult` with symbols + imports + (Python only) calls. It is designed to be called inside a multiprocessing worker.

- [ ] **Step 14.1: Create `src/repolens/indexer/__init__.py`** (empty)

- [ ] **Step 14.2: Create `tests/indexer/__init__.py`** (empty)

- [ ] **Step 14.3: Write the failing tests**

Create `tests/indexer/test_pipeline.py`:

```python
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
```

- [ ] **Step 14.4: Run tests; confirm they fail**

Run: `pytest tests/indexer/test_pipeline.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 14.5: Implement pipeline**

Create `src/repolens/indexer/pipeline.py`:

```python
"""Per-file indexing: read source, parse, resolve."""
from __future__ import annotations

from pathlib import Path

from repolens.parsers.base import ParseResult
from repolens.parsers.generic_parser import parse_generic
from repolens.parsers.python_parser import parse_python
from repolens.resolver.jedi_resolver import resolve_python


def _module_dotted_for_python(rel_path: str) -> str:
    no_ext = rel_path[:-3] if rel_path.endswith(".py") else rel_path
    parts = no_ext.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__main__"


def index_one_file(
    *,
    repo_root: Path,
    abs_path: Path,
    language: str,
) -> ParseResult:
    rel = abs_path.relative_to(repo_root).as_posix()
    try:
        source = abs_path.read_bytes()
    except OSError as e:
        return ParseResult(path=rel, language=language, error=f"read failed: {e}")

    if language == "python":
        result = parse_python(rel, source, module_dotted=_module_dotted_for_python(rel))
        if result.error is None and result.symbols:
            calls = resolve_python(
                repo_root=repo_root,
                file_rel_path=rel,
                source=source,
                symbols=result.symbols,
            )
            # Rebuild the dataclass replacing calls (frozen → use replace).
            from dataclasses import replace
            return replace(result, calls=calls)
        return result
    return parse_generic(rel, source, language=language)
```

- [ ] **Step 14.6: Run tests; confirm they pass**

Run: `pytest tests/indexer/test_pipeline.py -v`
Expected: 4 passed.

- [ ] **Step 14.7: Commit**

```bash
git add src/repolens/indexer/__init__.py src/repolens/indexer/pipeline.py tests/indexer/
git commit -m "feat(indexer): per-file pipeline (parse + resolve, language-routed)"
```

---

## Task 15: Orchestrator (parallel index + DB write)

**Files:**
- Create: `D:/project_something/src/repolens/indexer/orchestrator.py`
- Create: `D:/project_something/tests/indexer/test_orchestrator.py`

Orchestrator responsibilities:
1. Walk the repo (Task 8)
2. Run pipeline (Task 14) over every yielded file in a `multiprocessing.Pool` (size = `os.cpu_count() or 1`)
3. Stream results into a single SQLite write transaction (no per-file commit)
4. Fix up `calls.callee_id` after all symbols are inserted: a second pass joins `callee_qname` to `qualified_name`.
5. Set `meta.last_indexed_commit`.

Two-phase write rationale: callee resolution within a single tx requires symbols inserted first.

- [ ] **Step 15.1: Write the failing tests**

Create `tests/indexer/test_orchestrator.py`:

```python
import sqlite3
from pathlib import Path

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store


def test_full_reindex_populates_files_symbols(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(
        repo_root=tiny_repo_path,
        db_path=tmp_db_path,
        commit_hash="0" * 40,
    )
    conn = open_store(tmp_db_path)
    try:
        n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        assert n_files >= 3  # main.py + pkg/__init__.py + pkg/auth.py + pkg/db.py
        assert n_symbols > 0
    finally:
        conn.close()


def test_calls_callee_id_resolves_within_repo(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(repo_root=tiny_repo_path, db_path=tmp_db_path, commit_hash="0" * 40)
    conn: sqlite3.Connection = open_store(tmp_db_path)
    try:
        rows = conn.execute("""
            SELECT s_caller.qualified_name AS caller_qn,
                   c.callee_name,
                   c.callee_id,
                   s_callee.qualified_name AS callee_qn
            FROM calls c
            JOIN symbols s_caller ON s_caller.id = c.caller_id
            LEFT JOIN symbols s_callee ON s_callee.id = c.callee_id
        """).fetchall()
        # login_view -> authenticate must be RESOLVED (callee_id set, qname matches)
        login_to_auth = [
            r for r in rows
            if r["caller_qn"] == "main.login_view"
            and (r["callee_qn"] or "").endswith("authenticate")
        ]
        assert login_to_auth
        assert login_to_auth[0]["callee_id"] is not None
    finally:
        conn.close()


def test_meta_last_indexed_commit_is_set(tiny_repo_path: Path, tmp_db_path: Path):
    full_reindex(repo_root=tiny_repo_path, db_path=tmp_db_path, commit_hash="abc" + "0" * 37)
    conn = open_store(tmp_db_path)
    try:
        v = conn.execute("SELECT value FROM meta WHERE key='last_indexed_commit'").fetchone()
        assert v["value"] == "abc" + "0" * 37
    finally:
        conn.close()
```

- [ ] **Step 15.2: Run tests; confirm they fail**

Run: `pytest tests/indexer/test_orchestrator.py -v`
Expected: 3 errors / `ModuleNotFoundError`.

- [ ] **Step 15.3: Implement orchestrator**

Create `src/repolens/indexer/orchestrator.py`:

```python
"""Drive a full repo reindex: walk → pool-parse → batched DB write."""
from __future__ import annotations

import multiprocessing as mp
import os
from pathlib import Path

from repolens.indexer.pipeline import index_one_file
from repolens.parsers.base import ParseResult
from repolens.store.connection import open_store
from repolens.store.writes import (
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
)
from repolens.walker.walker import walk_repo


def _pool_worker(args: tuple[str, str, str]) -> ParseResult:
    repo_root_str, abs_path_str, language = args
    return index_one_file(
        repo_root=Path(repo_root_str),
        abs_path=Path(abs_path_str),
        language=language,
    )


def full_reindex(
    *,
    repo_root: Path,
    db_path: Path,
    commit_hash: str,
) -> None:
    """Re-index `repo_root` from scratch into `db_path`.

    Truncates the existing index file (caller is responsible for backups if any).
    """
    if db_path.exists():
        db_path.unlink()

    targets = list(walk_repo(repo_root))
    pool_args = [
        (str(repo_root), str(abs_path), language)
        for abs_path, language in targets
    ]
    n_workers = max(1, (os.cpu_count() or 1))

    if n_workers > 1 and len(pool_args) > 1:
        with mp.Pool(processes=n_workers) as pool:
            results = pool.map(_pool_worker, pool_args)
    else:
        results = [_pool_worker(a) for a in pool_args]

    conn = open_store(db_path)
    try:
        # Phase 1: insert files + symbols + imports; collect call edges for phase 2.
        file_id_by_rel: dict[str, int] = {}
        symbol_id_by_qname: dict[str, int] = {}
        pending_calls: list[tuple[int, str, str | None, int, int]] = []
        # (caller_id, callee_name, callee_qname, byte_start, byte_end)

        with conn:  # one transaction
            for r in results:
                if r.error and not r.symbols:
                    conn.execute(
                        "INSERT INTO errors (occurred_at, file_path, error_type, message, traceback)"
                        " VALUES (strftime('%s','now'), ?, ?, ?, NULL)",
                        (r.path, "parse", r.error),
                    )
                    continue
                fid = insert_file(
                    conn, path=r.path, language=r.language, commit_hash=commit_hash,
                )
                file_id_by_rel[r.path] = fid
                for s in r.symbols:
                    sid = insert_symbol(
                        conn,
                        file_id=fid, name=s.name, qualified_name=s.qualified_name,
                        kind=s.kind, signature=s.signature,
                        byte_start=s.byte_start, byte_end=s.byte_end,
                        line_start=s.line_start, line_end=s.line_end,
                        content_hash=s.content_hash, commit_hash=commit_hash,
                        is_public=s.is_public, resolution="full",
                    )
                    symbol_id_by_qname.setdefault(s.qualified_name, sid)
                for imp in r.imports:
                    insert_import(
                        conn, file_id=fid,
                        module=imp.module, imported_name=imp.imported_name, alias=imp.alias,
                    )

            # Phase 2: insert calls now that all symbol ids exist.
            for r in results:
                for c in r.calls:
                    caller_id = symbol_id_by_qname.get(c.caller_qname)
                    if caller_id is None:
                        continue
                    callee_id = symbol_id_by_qname.get(c.callee_qname) if c.callee_qname else None
                    insert_call(
                        conn, caller_id=caller_id,
                        callee_id=callee_id, callee_name=c.callee_name,
                        byte_start=c.byte_start, byte_end=c.byte_end,
                    )

            set_meta(conn, "last_indexed_commit", commit_hash)
    finally:
        conn.close()
```

- [ ] **Step 15.4: Run tests; confirm they pass**

Run: `pytest tests/indexer/test_orchestrator.py -v`
Expected: 3 passed.

- [ ] **Step 15.5: Commit**

```bash
git add src/repolens/indexer/orchestrator.py tests/indexer/test_orchestrator.py
git commit -m "feat(indexer): full_reindex orchestrator with two-phase write"
```

---

## Task 16: CLI scaffolding + `version`

**Files:**
- Create: `D:/project_something/src/repolens/cli/__init__.py`
- Create: `D:/project_something/src/repolens/cli/main.py`
- Create: `D:/project_something/src/repolens/cli/version.py`

- [ ] **Step 16.1: Create `src/repolens/cli/__init__.py`** (empty)

- [ ] **Step 16.2: Create `src/repolens/cli/main.py`**

```python
"""click root group."""
from __future__ import annotations

import click

from repolens import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="repolens")
def cli() -> None:
    """repolens — local-first MCP code index."""


# Subcommands register themselves below.
from repolens.cli.version import register as _register_version  # noqa: E402

_register_version(cli)
```

- [ ] **Step 16.3: Create `src/repolens/cli/version.py`**

```python
"""`repolens version` — print version info."""
from __future__ import annotations

import click

from repolens import __version__
from repolens.store.schema import SCHEMA_VERSION


def register(group: click.Group) -> None:
    @group.command()
    def version() -> None:
        """Print repolens version + schema version."""
        click.echo(f"repolens {__version__}")
        click.echo(f"schema_version {SCHEMA_VERSION}")
```

- [ ] **Step 16.4: Smoke-test the CLI**

Run: `python -m repolens version`
Expected:
```
repolens 0.0.1
schema_version 1
```

Run: `python -m repolens --help`
Expected: top-level help with `version` listed under Commands.

- [ ] **Step 16.5: Commit**

```bash
git add src/repolens/cli/__init__.py src/repolens/cli/main.py src/repolens/cli/version.py
git commit -m "feat(cli): click skeleton + 'repolens version'"
```

---

## Task 17: `repolens init` command

**Files:**
- Create: `D:/project_something/src/repolens/cli/init.py`
- Modify: `D:/project_something/src/repolens/cli/main.py`
- Create: `D:/project_something/tests/cli/__init__.py`
- Create: `D:/project_something/tests/cli/test_init.py`

`repolens init` runs in the current directory (or `--repo PATH`), reads HEAD commit (errors if not a git repo), runs `full_reindex` into `<repo>/.repolens/index.db`, prints a summary.

Git-hook installation is **deferred to Plan 02**. Plan 01 ships init that ONLY builds the index.

- [ ] **Step 17.1: Create `tests/cli/__init__.py`** (empty)

- [ ] **Step 17.2: Write the failing test**

Create `tests/cli/test_init.py`:

```python
import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli


def _git_init_repo(target: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=target, check=True, capture_output=True,
    )


def test_init_builds_index_db(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0, result.output
    assert (work / ".repolens" / "index.db").exists()
    assert "files indexed" in result.output


def test_init_errors_on_non_git_dir(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(tmp_path)])
    assert result.exit_code != 0
    assert "git" in result.output.lower()
```

- [ ] **Step 17.3: Run tests; confirm they fail**

Run: `pytest tests/cli/test_init.py -v`
Expected: 2 errors / `ModuleNotFoundError` (init module missing).

- [ ] **Step 17.4: Create `src/repolens/cli/init.py`**

```python
"""`repolens init` — build the L1 index."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    def init(repo: str) -> None:
        """Build the initial L1 index for a Python repository."""
        repo_path = Path(repo).resolve()
        commit = head_commit_hash(repo_path)
        if commit is None:
            raise click.ClickException(
                f"{repo_path} is not a git repository (or has no commits)."
            )

        db_path = repo_path / ".repolens" / "index.db"
        click.echo(f"Indexing {repo_path} @ {commit[:12]}...")

        t0 = time.monotonic()
        full_reindex(repo_root=repo_path, db_path=db_path, commit_hash=commit)
        elapsed = time.monotonic() - t0

        # Report stats
        conn = open_store(db_path)
        try:
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            n_calls = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        finally:
            conn.close()

        click.echo(f"  {n_files} files indexed, {n_symbols} symbols, {n_calls} call edges")
        click.echo(f"  done in {elapsed:.1f}s -> {db_path}")
```

- [ ] **Step 17.5: Wire init into main**

Edit `src/repolens/cli/main.py`. Replace its current contents with:

```python
"""click root group."""
from __future__ import annotations

import click

from repolens import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="repolens")
def cli() -> None:
    """repolens — local-first MCP code index."""


from repolens.cli.init import register as _register_init  # noqa: E402
from repolens.cli.version import register as _register_version  # noqa: E402

_register_version(cli)
_register_init(cli)
```

- [ ] **Step 17.6: Run tests; confirm they pass**

Run: `pytest tests/cli/test_init.py -v`
Expected: 2 passed.

- [ ] **Step 17.7: Smoke-test on the tiny fixture**

Run from `D:/project_something`:
```bash
python -m repolens init --repo tests/fixtures/tiny_python_repo
```

Expected: error about not a git repo (the fixture isn't tracked as its own repo). This is correct; it confirms the guard works.

- [ ] **Step 17.8: Commit**

```bash
git add src/repolens/cli/init.py src/repolens/cli/main.py tests/cli/
git commit -m "feat(cli): 'repolens init' builds .repolens/index.db"
```

---

## Task 18: `repolens doctor` (minimal)

**Files:**
- Create: `D:/project_something/src/repolens/cli/doctor.py`
- Modify: `D:/project_something/src/repolens/cli/main.py`

`doctor` reports schema version, last indexed commit, file count, recent error count. Surfaces errors stored in the `errors` table.

- [ ] **Step 18.1: Create `src/repolens/cli/doctor.py`**

```python
"""`repolens doctor` — surface index health + recent errors."""
from __future__ import annotations

from pathlib import Path

import click

from repolens.store.connection import open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True)
    def doctor(repo: str) -> None:
        """Report index health and recent errors."""
        repo_path = Path(repo).resolve()
        db_path = repo_path / ".repolens" / "index.db"
        if not db_path.exists():
            raise click.ClickException(
                f"no index at {db_path} — run 'repolens init' first."
            )
        conn = open_store(db_path)
        try:
            schema_version = conn.execute(
                "SELECT value FROM meta WHERE key='schema_version'"
            ).fetchone()["value"]
            last_commit_row = conn.execute(
                "SELECT value FROM meta WHERE key='last_indexed_commit'"
            ).fetchone()
            last_commit = last_commit_row["value"] if last_commit_row else "(none)"
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            n_errors = conn.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
            recent_errors = conn.execute(
                "SELECT file_path, error_type, message FROM errors "
                "ORDER BY occurred_at DESC LIMIT 5"
            ).fetchall()
        finally:
            conn.close()

        click.echo(f"schema_version: {schema_version}")
        click.echo(f"last_indexed_commit: {last_commit}")
        click.echo(f"files: {n_files}")
        click.echo(f"symbols: {n_symbols}")
        click.echo(f"errors_total: {n_errors}")
        if recent_errors:
            click.echo("recent errors:")
            for row in recent_errors:
                click.echo(f"  - [{row['error_type']}] {row['file_path']}: {row['message']}")
```

- [ ] **Step 18.2: Wire doctor into main**

Edit `src/repolens/cli/main.py`. Add the doctor import and registration:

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
from repolens.cli.version import register as _register_version  # noqa: E402

_register_version(cli)
_register_init(cli)
_register_doctor(cli)
```

- [ ] **Step 18.3: Smoke-test**

Run: `python -m repolens doctor --help`
Expected: help text appears.

- [ ] **Step 18.4: Commit**

```bash
git add src/repolens/cli/doctor.py src/repolens/cli/main.py
git commit -m "feat(cli): 'repolens doctor' reports schema, files, errors"
```

---

## Task 19: End-to-end integration test

**Files:**
- Create: `D:/project_something/tests/integration/__init__.py`
- Create: `D:/project_something/tests/integration/test_first_index_e2e.py`

This is the gate that says Plan 01 is shippable: the full `init → query` loop works on a real-ish Python repo.

- [ ] **Step 19.1: Create `tests/integration/__init__.py`** (empty)

- [ ] **Step 19.2: Write the integration test**

Create `tests/integration/test_first_index_e2e.py`:

```python
"""End-to-end: clone fixture → git init → repolens init → query SQLite directly."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store


def _git_init_with_commit(target: Path) -> str:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=target, check=True, capture_output=True,
    )
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=target, check=True, capture_output=True, text=True,
    )
    return out.stdout.strip()


@pytest.mark.integration
def test_init_then_query(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny"
    shutil.copytree(tiny_repo_path, work)
    head = _git_init_with_commit(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0, result.output

    db = work / ".repolens" / "index.db"
    assert db.exists()

    conn = open_store(db)
    try:
        # 1. main.login_view exists
        row = conn.execute(
            "SELECT id, qualified_name FROM symbols WHERE qualified_name = ?",
            ("main.login_view",),
        ).fetchone()
        assert row is not None

        # 2. authenticate exists
        row2 = conn.execute(
            "SELECT id FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.authenticate",),
        ).fetchone()
        assert row2 is not None

        # 3. login_view -> authenticate edge resolved
        edge = conn.execute(
            """
            SELECT c.callee_id, s2.qualified_name AS callee_qn
            FROM calls c
            JOIN symbols s ON s.id = c.caller_id
            LEFT JOIN symbols s2 ON s2.id = c.callee_id
            WHERE s.qualified_name = ?
              AND c.callee_name = ?
            """,
            ("main.login_view", "authenticate"),
        ).fetchone()
        assert edge is not None
        assert edge["callee_id"] is not None
        assert (edge["callee_qn"] or "").endswith("authenticate")

        # 4. _hash_unused has is_public = 0
        priv = conn.execute(
            "SELECT is_public FROM symbols WHERE qualified_name = ?",
            ("pkg.auth._hash_unused",),
        ).fetchone()
        assert priv is not None
        assert priv["is_public"] == 0

        # 5. last_indexed_commit matches what git reported
        meta = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta["value"] == head
    finally:
        conn.close()


@pytest.mark.integration
def test_doctor_reports_after_init(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny2"
    shutil.copytree(tiny_repo_path, work)
    _git_init_with_commit(work)

    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work)])
    res = runner.invoke(cli, ["doctor", "--repo", str(work)])
    assert res.exit_code == 0
    assert "schema_version: 1" in res.output
    assert "files:" in res.output
    assert "symbols:" in res.output
```

- [ ] **Step 19.3: Run the integration test**

Run: `pytest tests/integration -v -m integration`
Expected: 2 passed.

- [ ] **Step 19.4: Run the FULL test suite**

Run: `pytest -v`
Expected: all tests pass (target: ~50+ tests across unit + integration).

- [ ] **Step 19.5: Run the full suite with coverage**

Run: `pytest --cov=src/repolens --cov-report=term-missing`
Expected: coverage on `src/repolens/store`, `walker`, `parsers`, `resolver`, `indexer`, `util`, `cli` is >85%. (If lower, add tests for uncovered branches before considering Plan 01 done.)

- [ ] **Step 19.6: Run ruff**

Run: `ruff check src tests`
Expected: `All checks passed!`

- [ ] **Step 19.7: Commit**

```bash
git add tests/integration/
git commit -m "test: end-to-end integration test for full init+query loop"
```

---

## Task 20: README — Plan 01 milestone notes

**Files:**
- Modify: `D:/project_something/README.md`

- [ ] **Step 20.1: Update README**

Replace `D:/project_something/README.md` contents with:

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 01 (L1 indexer foundation) complete. See [docs/plans](docs/plans).

## Try it (developer install)

```bash
git clone <this repo>
cd project_something
python -m venv .venv && . .venv/Scripts/activate     # Windows
# or:                  source .venv/bin/activate     # Unix
pip install -e ".[dev]"
pytest                                                # full suite should pass
```

## Index a Python repository

```bash
cd /path/to/your/python/repo
python -m repolens init       # builds .repolens/index.db
python -m repolens doctor     # reports stats
```

## Roadmap

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | upcoming | diff-driven updates |
| 03 — MCP server + 7 tools | upcoming | AI consumption surface |
| 04 — L2 lazy semantic cache + delta computer | upcoming | Ollama-backed summaries |
| 05 — L3 embeddings (opt-in) | upcoming | conceptual queries |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
```

- [ ] **Step 20.2: Commit**

```bash
git add README.md
git commit -m "docs: README with install + roadmap after Plan 01"
```

---

## Plan 01 — Done

After Task 20, you should have:
- 20 tasks completed, ~80–100 commits.
- Full test suite passing (unit + integration).
- `python -m repolens init` working on a real git-tracked Python repo.
- Coverage > 85% on the code we added.
- `ruff check` clean.

**What ships at end of Plan 01:** a CLI tool that, given any git-tracked Python repository, builds a SQLite index of every function/class/method with content-hashed identity, resolved call edges, and full provenance (file/byte-range/commit). The MCP surface, incremental updates, semantic cache, embeddings, and benchmark are subsequent plans — but Plan 01's output is already independently useful (you can answer "what calls X?" directly via `sqlite3 .repolens/index.db`).

**What's deferred:** all git-hook installation logic (Plan 02), all MCP code (Plan 03), all LLM/Ollama usage (Plan 04), all embeddings (Plan 05).
