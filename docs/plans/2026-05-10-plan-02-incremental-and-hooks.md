# repolens — Plan 02: Incremental Reindex + Git Hooks

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a working `repolens reindex` that reads `git diff` between the last indexed commit and HEAD, computes a reverse-deps closure, and incrementally updates the L1 SQLite index — plus install non-blocking `post-commit`/`post-merge`/`post-checkout` git hooks during `repolens init` so updates happen automatically.

**Architecture:** A new `incremental/` subsystem orchestrates: (1) parse git diff → classify A/M/D/R; (2) compute reverse-deps via the existing `calls` table (callers of changed symbols also get re-indexed); (3) detect drift (rebase/reset → fall back to full rebuild); (4) UPSERT in a single SQLite transaction. Schema bumps to v2 to add a `commit_history` rolling-window table (N=200) supporting the future `changes_since` MCP tool. A separate `hooks/` subsystem installs idempotent shell-script hooks marked with a sentinel comment block.

**Tech Stack:** Same as Plan 01 — Python 3.11+, SQLite, tree-sitter, Jedi, click, pytest.

---

## File Structure (created or modified by this plan)

```
src/repolens/
├── store/
│   ├── schema.py                  [MODIFIED] bump to v2; add commit_history
│   ├── connection.py              [MODIFIED] handle 1→2 migration
│   └── writes.py                  [MODIFIED] add upsert/delete helpers
├── incremental/                   [NEW]
│   ├── __init__.py
│   ├── diff.py                    git-diff parsing
│   ├── reverse_deps.py            reverse-deps closure
│   ├── drift.py                   rebase/reset detection
│   └── reindex.py                 incremental orchestrator
├── hooks/                         [NEW]
│   ├── __init__.py
│   └── install.py                 install/uninstall git hooks (idempotent)
└── cli/
    ├── reindex.py                 [NEW] `repolens reindex` command
    ├── init.py                    [MODIFIED] add --no-hooks; install by default
    └── main.py                    [MODIFIED] register reindex

tests/
├── conftest.py                    [MODIFIED] add `git_python_repo` factory fixture
├── store/
│   └── test_connection.py         [MODIFIED] migration v1→v2 test
├── incremental/                   [NEW]
│   ├── __init__.py
│   ├── test_diff.py
│   ├── test_reverse_deps.py
│   ├── test_drift.py
│   └── test_reindex.py
├── hooks/                         [NEW]
│   ├── __init__.py
│   └── test_install.py
├── cli/
│   └── test_reindex.py            [NEW]
└── integration/
    └── test_incremental_e2e.py    [NEW]
```

**Total task count:** 14.

---

## Task 1: Schema v2 — add `commit_history` table

**Files:**
- Modify: `src/repolens/store/schema.py`
- Modify: `tests/store/test_schema.py`

The spec (§5) requires a `commit_history` rolling-window table backing `changes_since`. We add it now (Plan 02) so the incremental reindex code can populate it from the start.

- [ ] **Step 1.1: Add a failing test for the new table**

Edit `tests/store/test_schema.py`. Append:

```python
def test_commit_history_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert "commit_history" in names


def test_commit_history_columns(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    cols = {r["name"] for r in cur.execute("PRAGMA table_info(commit_history)")}
    assert {"seq", "commit_hash", "indexed_at"}.issubset(cols)


def test_schema_version_is_2():
    assert SCHEMA_VERSION == 2
```

- [ ] **Step 1.2: Run tests to verify they fail**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_schema.py -v`
Expected: 3 failures — `commit_history` not in tables, `SCHEMA_VERSION` is still 1.

- [ ] **Step 1.3: Add `commit_history` to schema and bump version**

Edit `src/repolens/store/schema.py`. Change `SCHEMA_VERSION = 1` to `SCHEMA_VERSION = 2`. Insert these statements into `SCHEMA_STATEMENTS` immediately *before* the final `INSERT OR REPLACE INTO meta` statement:

```python
    """
    CREATE TABLE IF NOT EXISTS commit_history (
        seq         INTEGER PRIMARY KEY,
        commit_hash TEXT UNIQUE NOT NULL,
        indexed_at  INTEGER NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_commit_history_hash ON commit_history(commit_hash);",
```

The full SCHEMA_STATEMENTS list now has the same shape as before, with these two strings inserted as the second-to-last and third-to-last elements of the list (the final element remains the `INSERT OR REPLACE INTO meta ('schema_version', '2')` — and because that f-string interpolates `SCHEMA_VERSION`, the inserted value becomes `'2'` automatically).

- [ ] **Step 1.4: Run tests to verify they pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_schema.py -v`
Expected: 7 passed (4 existing + 3 new).

- [ ] **Step 1.5: Commit**

```bash
git add src/repolens/store/schema.py tests/store/test_schema.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): schema v2 — add commit_history rolling-window table"
```

---

## Task 2: Schema migration v1 → v2

**Files:**
- Modify: `src/repolens/store/connection.py`
- Modify: `tests/store/test_connection.py`

When a user upgrades repolens, an existing `index.db` may be at schema v1. We must migrate (add the new `commit_history` table) without forcing a full rebuild.

- [ ] **Step 2.1: Write a failing migration test**

Edit `tests/store/test_connection.py`. Append:

```python
def test_open_migrates_v1_to_v2(tmp_db_path: Path):
    """A db that was created at schema_version=1 should auto-migrate to 2 on open."""
    # Manually create a v1-shaped db (no commit_history table, schema_version=1).
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '1');
    """)
    raw.commit()
    raw.close()

    conn = open_store(tmp_db_path)
    try:
        # commit_history table now exists.
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='commit_history'"
        ).fetchall()
        assert len(rows) == 1
        # schema_version was bumped.
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()
```

- [ ] **Step 2.2: Run tests to verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_connection.py -v`
Expected: `test_open_migrates_v1_to_v2` fails with `SchemaTooNewError` (current code rejects old schemas).

- [ ] **Step 2.3: Implement migration**

Edit `src/repolens/store/connection.py`. Replace the entire file with:

```python
"""Open + migrate the SQLite store."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.store.schema import SCHEMA_STATEMENTS, SCHEMA_VERSION


class SchemaTooNewError(RuntimeError):
    """Raised when the on-disk schema_version is newer than this binary supports."""


# Per-version migration steps. Each entry is the SQL to run when migrating
# FROM that version to the next. Keys are integers; the value is a list of
# `executescript`-compatible strings.
_MIGRATIONS: dict[int, list[str]] = {
    1: [
        """
        CREATE TABLE IF NOT EXISTS commit_history (
            seq         INTEGER PRIMARY KEY,
            commit_hash TEXT UNIQUE NOT NULL,
            indexed_at  INTEGER NOT NULL
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_commit_history_hash ON commit_history(commit_hash);",
    ],
}


def _apply_migrations(conn: sqlite3.Connection, from_version: int) -> None:
    cur = conn.cursor()
    v = from_version
    while v < SCHEMA_VERSION:
        steps = _MIGRATIONS.get(v)
        if steps is None:
            raise SchemaTooNewError(
                f"no migration from schema {v} to {v + 1}; "
                "run 'repolens reindex --rebuild'."
            )
        for stmt in steps:
            cur.executescript(stmt)
        v += 1
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def open_store(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite store at `path`.

    - Creates parent dir if missing.
    - Applies schema on first open.
    - Migrates older schemas forward when possible.
    - Enables WAL journaling.
    - Sets row_factory to sqlite3.Row.
    - Raises SchemaTooNewError if the on-disk schema_version > SCHEMA_VERSION
      or if no migration path is registered.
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
        try:
            _apply_migrations(conn, on_disk)
        except SchemaTooNewError:
            conn.close()
            raise
    return conn
```

- [ ] **Step 2.4: Update `test_open_rejects_old_schema_version`**

This test was written against the old "reject anything < SCHEMA_VERSION" behavior; with migrations, v1 is now accepted. Adjust the test to use a version that has *no migration path* (e.g. version 0, which `_MIGRATIONS` has no entry for):

In `tests/store/test_connection.py`, replace the existing `test_open_rejects_old_schema_version` body:

```python
def test_open_rejects_old_schema_version(tmp_db_path: Path):
    """Schema versions older than any registered migration must error."""
    conn = open_store(tmp_db_path)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='schema_version'",
        ("0",),  # no migration registered for 0 → 1
    )
    conn.commit()
    conn.close()

    with pytest.raises(SchemaTooNewError):
        open_store(tmp_db_path)
```

- [ ] **Step 2.5: Run tests; verify all pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_connection.py -v`
Expected: 8 passed (7 existing + 1 new migration test).

- [ ] **Step 2.6: Commit**

```bash
git add src/repolens/store/connection.py tests/store/test_connection.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): forward schema migrations (v1→v2 adds commit_history)"
```

---

## Task 3: Bulk write helpers — UPSERT + delete-by-file

**Files:**
- Modify: `src/repolens/store/writes.py`
- Modify: `tests/store/test_writes.py`

For incremental updates we need two new operations: (a) delete all rows belonging to a file (so we can re-insert them cleanly), and (b) append a commit to `commit_history` while pruning beyond N=200.

- [ ] **Step 3.1: Write failing tests**

Append to `tests/store/test_writes.py`:

```python
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
)


def test_delete_file_cascades_symbols_calls_imports(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        sid = insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None, byte_start=0, byte_end=10,
            line_start=1, line_end=1, content_hash="d" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        insert_call(
            conn, caller_id=sid, callee_id=None, callee_name="bar",
            byte_start=5, byte_end=8,
        )
        insert_import(conn, file_id=fid, module="os", imported_name="path", alias=None)

        delete_file_and_all_records(conn, path="x.py")

        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0
    finally:
        conn.close()


def test_delete_file_no_op_if_missing(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        # Should not raise even though "ghost.py" was never inserted.
        delete_file_and_all_records(conn, path="ghost.py")
    finally:
        conn.close()


def test_append_commit_history_records(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=1000)
        append_commit_history(conn, commit_hash="b" * 40, indexed_at=1001)
        rows = conn.execute(
            "SELECT commit_hash, indexed_at FROM commit_history ORDER BY seq"
        ).fetchall()
        assert [r["commit_hash"] for r in rows] == ["a" * 40, "b" * 40]
    finally:
        conn.close()


def test_append_commit_history_dedup(tmp_db_path: Path):
    """Same commit_hash inserted twice should keep one row, update indexed_at."""
    conn = open_store(tmp_db_path)
    try:
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=1000)
        append_commit_history(conn, commit_hash="a" * 40, indexed_at=2000)
        rows = conn.execute("SELECT * FROM commit_history WHERE commit_hash=?",
                            ("a" * 40,)).fetchall()
        assert len(rows) == 1
        assert rows[0]["indexed_at"] == 2000
    finally:
        conn.close()


def test_append_commit_history_caps_at_200(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        for i in range(210):
            append_commit_history(conn, commit_hash=f"{i:040x}", indexed_at=i)
        n = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n == 200
        # Oldest 10 should have been evicted.
        oldest = conn.execute(
            "SELECT commit_hash FROM commit_history ORDER BY seq ASC LIMIT 1"
        ).fetchone()
        assert oldest["commit_hash"] == f"{10:040x}"
    finally:
        conn.close()
```

- [ ] **Step 3.2: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v`
Expected: 5 failures — `delete_file_and_all_records` and `append_commit_history` don't exist.

- [ ] **Step 3.3: Implement the new helpers**

Append to `src/repolens/store/writes.py`:

```python
COMMIT_HISTORY_CAP: int = 200


def delete_file_and_all_records(conn: sqlite3.Connection, *, path: str) -> None:
    """Delete the row for `path` from `files` plus all dependent symbols/calls/imports.

    Foreign-key cascades are NOT relied on (FK ON DELETE CASCADE was not
    declared in the schema). We manually delete in reverse-dependency order.
    No-op if `path` is not in the index.
    """
    row = conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()
    if row is None:
        return
    file_id = row["id"]
    # Symbol IDs we'll need to clear calls for.
    sym_rows = conn.execute(
        "SELECT id FROM symbols WHERE file_id=?", (file_id,)
    ).fetchall()
    sym_ids = [r["id"] for r in sym_rows]
    if sym_ids:
        placeholders = ",".join("?" * len(sym_ids))
        conn.execute(
            f"DELETE FROM calls WHERE caller_id IN ({placeholders})",
            sym_ids,
        )
        # Calls FROM other files where callee_id pointed at one of these symbols
        # become unresolved (NULL) — preserve the call edge but clear the FK.
        conn.execute(
            f"UPDATE calls SET callee_id = NULL WHERE callee_id IN ({placeholders})",
            sym_ids,
        )
    conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM imports WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM files WHERE id=?", (file_id,))


def append_commit_history(
    conn: sqlite3.Connection,
    *,
    commit_hash: str,
    indexed_at: int,
) -> None:
    """Append `commit_hash` to the rolling commit-history window.

    - If `commit_hash` already exists, updates `indexed_at` in place.
    - Caps the table at COMMIT_HISTORY_CAP rows (oldest evicted by `seq`).
    """
    conn.execute(
        "INSERT INTO commit_history (commit_hash, indexed_at) VALUES (?, ?) "
        "ON CONFLICT(commit_hash) DO UPDATE SET indexed_at=excluded.indexed_at",
        (commit_hash, indexed_at),
    )
    excess = conn.execute(
        "SELECT COUNT(*) FROM commit_history"
    ).fetchone()[0] - COMMIT_HISTORY_CAP
    if excess > 0:
        conn.execute(
            "DELETE FROM commit_history WHERE seq IN ("
            "  SELECT seq FROM commit_history ORDER BY seq ASC LIMIT ?"
            ")",
            (excess,),
        )
```

- [ ] **Step 3.4: Run tests; verify all pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v`
Expected: 10 passed.

- [ ] **Step 3.5: Commit**

```bash
git add src/repolens/store/writes.py tests/store/test_writes.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): delete_file_and_all_records + append_commit_history helpers"
```

---

## Task 4: Shared `git_python_repo` fixture

**Files:**
- Modify: `tests/conftest.py`

Several Plan-02 tests need a real on-disk git repo seeded with our `tiny_python_repo` fixture, indexed by repolens. A shared factory keeps each test small.

- [ ] **Step 4.1: Add the fixture**

Append to `tests/conftest.py`:

```python
import shutil
import subprocess
from collections.abc import Callable


def _git(target: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=target, check=check, capture_output=True, text=True,
    )


@pytest.fixture
def git_python_repo(tmp_path: Path) -> Callable[[], Path]:
    """Factory that materializes the tiny_python_repo fixture as a real git repo.

    Returns a callable; calling it copies the bundled tree into a fresh
    tmp_path subdir, runs `git init -b main`, makes one commit, and returns
    the repo path. Use it as:

        repo = git_python_repo()
        # repo now has tiny_python_repo files + one commit on main
    """
    def _factory() -> Path:
        idx = len([p for p in tmp_path.iterdir() if p.is_dir()])
        work = tmp_path / f"repo_{idx}"
        shutil.copytree(TINY_REPO, work)
        _git(work, "init", "-b", "main")
        _git(work, "add", "-A")
        _git(work, "commit", "-m", "init")
        return work
    return _factory
```

- [ ] **Step 4.2: Smoke-test the fixture**

Append a quick test to `tests/conftest.py` is NOT done — instead, fixtures are validated by their consumers. We'll exercise this fixture in Task 8 onward. For now just verify the test suite still collects:

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest --collect-only -q 2>&1 | tail -3`
Expected: collection succeeds (no syntax errors in conftest).

- [ ] **Step 4.3: Commit**

```bash
git add tests/conftest.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test: add git_python_repo factory fixture for incremental tests"
```

---

## Task 5: Git-diff parsing module

**Files:**
- Create: `src/repolens/incremental/__init__.py`
- Create: `src/repolens/incremental/diff.py`
- Create: `tests/incremental/__init__.py`
- Create: `tests/incremental/test_diff.py`

`git diff <last>..HEAD --name-status` emits one line per changed file: `<status>\t<path>` (or for renames `R<score>\t<old>\t<new>`). We parse it into a list of records.

- [ ] **Step 5.1: Create empty packages**

```bash
cd "D:/project_something"
mkdir src/repolens/incremental tests/incremental
type nul > src/repolens/incremental/__init__.py    # Windows
type nul > tests/incremental/__init__.py
```

(On Unix the `type nul` becomes `: > src/...` or just create empty files via your editor / Write tool.)

- [ ] **Step 5.2: Write the failing tests**

Create `tests/incremental/test_diff.py`:

```python
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.diff import (
    DiffEntry,
    diff_files_between,
)


def test_modified_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    head_initial = (repo / "main.py").read_text()
    (repo / "main.py").write_text(head_initial + "\n# touched\n")

    import subprocess
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "tweak"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("M", "main.py") in paths


def test_added_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "new_module.py").write_text("def fresh(): pass\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "add"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("A", "new_module.py") in paths


def test_deleted_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "pkg" / "db.py").unlink()
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "del"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("D", "pkg/db.py") in paths


def test_renamed_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "pkg" / "db.py").rename(repo / "pkg" / "store.py")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "rename"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    renames = [e for e in entries if e.status == "R"]
    assert renames, f"expected at least one rename, got: {entries}"
    r = renames[0]
    assert r.old_path == "pkg/db.py"
    assert r.path == "pkg/store.py"


def test_returns_empty_when_no_changes(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    entries = diff_files_between(repo, head, "HEAD")
    assert entries == []
```

- [ ] **Step 5.3: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_diff.py -v`
Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 5.4: Implement the diff parser**

Create `src/repolens/incremental/diff.py`:

```python
"""Parse `git diff --name-status` between two commits into structured entries."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DiffEntry:
    status: str           # one of: A, M, D, R, T (typechange), C (copy)
    path: str             # repo-relative posix path; for renames this is NEW path
    old_path: str | None  # populated only for R/C entries (the source path)


_INTERESTING_STATUS = frozenset({"A", "M", "D", "R", "T", "C"})


def diff_files_between(
    repo: Path,
    base: str,
    head: str,
) -> list[DiffEntry]:
    """Return the list of file changes between commits `base` and `head`.

    Uses `git diff --name-status -M` so renames are reported as `R<score>`.
    Returns [] when no changes (or when base == head).
    Raises subprocess.CalledProcessError if git itself fails.
    """
    if base == head:
        return []
    result = subprocess.run(
        ["git", "diff", "--name-status", "-M", f"{base}..{head}"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    entries: list[DiffEntry] = []
    for raw in result.stdout.splitlines():
        if not raw.strip():
            continue
        parts = raw.split("\t")
        status_raw = parts[0]
        first_char = status_raw[0]
        if first_char not in _INTERESTING_STATUS:
            continue
        if first_char in ("R", "C") and len(parts) >= 3:
            entries.append(DiffEntry(
                status=first_char,
                path=parts[2].replace("\\", "/"),
                old_path=parts[1].replace("\\", "/"),
            ))
        elif len(parts) >= 2:
            entries.append(DiffEntry(
                status=first_char,
                path=parts[1].replace("\\", "/"),
                old_path=None,
            ))
    return entries
```

- [ ] **Step 5.5: Run tests; verify pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_diff.py -v`
Expected: 5 passed.

- [ ] **Step 5.6: Lint and commit**

```bash
.venv/Scripts/python.exe -m ruff check src/repolens/incremental tests/incremental
```

Expected: clean.

```bash
git add src/repolens/incremental/__init__.py src/repolens/incremental/diff.py tests/incremental/__init__.py tests/incremental/test_diff.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(incremental): parse 'git diff --name-status' into DiffEntry records"
```

---

## Task 6: Reverse-deps closure

**Files:**
- Create: `src/repolens/incremental/reverse_deps.py`
- Create: `tests/incremental/test_reverse_deps.py`

When a Python file `F` changes, files that *call into* symbols defined in `F` may need re-resolution: the callee's signature could have changed, or the symbol could have moved/been renamed. We compute the reverse-dependency closure by querying the existing `calls` table.

- [ ] **Step 6.1: Write the failing tests**

Create `tests/incremental/test_reverse_deps.py`:

```python
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.reverse_deps import compute_reverse_deps
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def test_reverse_deps_finds_caller(git_python_repo: Callable[[], Path], tmp_path: Path):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        # main.py calls into pkg/auth.py via login_view -> authenticate.
        # If pkg/auth.py changed, main.py must be re-resolved.
        deps = compute_reverse_deps(conn, changed_files={"pkg/auth.py"})
        assert "main.py" in deps
        # The originally-changed file is also returned (it must itself be reparsed).
        assert "pkg/auth.py" in deps
    finally:
        conn.close()


def test_reverse_deps_handles_no_callers(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        # Nothing imports main.py (it's the entrypoint), so changing main.py
        # only re-indexes itself.
        deps = compute_reverse_deps(conn, changed_files={"main.py"})
        assert deps == {"main.py"}
    finally:
        conn.close()


def test_reverse_deps_unknown_file_returns_only_self(
    git_python_repo: Callable[[], Path],
):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))

    conn = open_store(db)
    try:
        deps = compute_reverse_deps(conn, changed_files={"never_indexed.py"})
        assert deps == {"never_indexed.py"}
    finally:
        conn.close()
```

- [ ] **Step 6.2: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_reverse_deps.py -v`
Expected: 3 errors / `ModuleNotFoundError`.

- [ ] **Step 6.3: Implement reverse-deps**

Create `src/repolens/incremental/reverse_deps.py`:

```python
"""Compute the reverse-dependency closure for a set of changed files.

Given files {F1, F2, ...}, return all files that should be reparsed:
- The changed files themselves.
- Files containing symbols that CALL into any symbol defined in a changed file.

This is intentionally one-hop. Multi-hop closure (callers of callers ...)
is overkill for v1: a symbol's transitive callers don't need to re-parse
unless the immediate caller's signature also changed.
"""
from __future__ import annotations

import sqlite3


def compute_reverse_deps(
    conn: sqlite3.Connection,
    *,
    changed_files: set[str],
) -> set[str]:
    """Return the set of files that must be reparsed given `changed_files`."""
    if not changed_files:
        return set()

    placeholders = ",".join("?" * len(changed_files))
    rows = conn.execute(
        f"""
        SELECT DISTINCT caller_file.path AS path
        FROM symbols callee
        JOIN files callee_file ON callee_file.id = callee.file_id
        JOIN calls c ON c.callee_id = callee.id
        JOIN symbols caller ON caller.id = c.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        WHERE callee_file.path IN ({placeholders})
        """,
        list(changed_files),
    ).fetchall()
    deps = {r["path"] for r in rows}
    deps.update(changed_files)
    return deps
```

- [ ] **Step 6.4: Run tests; verify pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_reverse_deps.py -v`
Expected: 3 passed.

- [ ] **Step 6.5: Commit**

```bash
.venv/Scripts/python.exe -m ruff check src/repolens/incremental tests/incremental
git add src/repolens/incremental/reverse_deps.py tests/incremental/test_reverse_deps.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(incremental): one-hop reverse-deps closure via calls table"
```

---

## Task 7: Drift detection

**Files:**
- Create: `src/repolens/incremental/drift.py`
- Create: `tests/incremental/test_drift.py`

If the user rebases, hard-resets, or jumps branches with significant divergence, the on-disk index may be inconsistent with HEAD. We detect drift via two cheap heuristics and signal the caller to fall back to a full rebuild.

- [ ] **Step 7.1: Write the failing tests**

Create `tests/incremental/test_drift.py`:

```python
import random
import subprocess
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.drift import is_drifted
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def test_no_drift_after_clean_index(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    conn = open_store(db)
    try:
        assert is_drifted(conn, repo_root=repo, last_indexed=head, head=head) is False
    finally:
        conn.close()


def test_drift_when_content_hash_mismatches(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    # Mutate an indexed file's bytes WITHOUT changing the index — this simulates
    # a divergent state (e.g. user did `git reset --hard <other-branch>`).
    (repo / "main.py").write_text("# wholly different content\nx = 1\n")

    conn = open_store(db)
    try:
        # Pretend the index thinks it's at HEAD but the working tree doesn't match.
        assert is_drifted(
            conn, repo_root=repo, last_indexed=head, head=head, sample_size=5
        ) is True
    finally:
        conn.close()


def test_drift_when_last_indexed_commit_unknown(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    conn = open_store(db)
    try:
        # An imaginary commit hash that doesn't exist in the repo's history.
        ghost = "f" * 40
        assert is_drifted(conn, repo_root=repo, last_indexed=ghost, head=head) is True
    finally:
        conn.close()


def test_drift_when_jump_exceeds_horizon(git_python_repo: Callable[[], Path]):
    """A commit jump far past the configured horizon triggers drift."""
    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    head = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=head)

    # Add 12 more commits; jumping back to the original is "far" by default.
    for i in range(12):
        (repo / "main.py").write_text(f"# tick {i}\n")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", f"t{i}"],
            cwd=repo, check=True, capture_output=True,
        )
    new_head = head_commit_hash(repo)

    conn = open_store(db)
    try:
        # last_indexed is the 13-commits-ago original; HEAD is far away.
        # Default jump horizon is 10; this should drift.
        assert is_drifted(
            conn, repo_root=repo, last_indexed=head, head=new_head, jump_horizon=10
        ) is True
    finally:
        conn.close()
```

- [ ] **Step 7.2: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_drift.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 7.3: Implement drift detection**

Create `src/repolens/incremental/drift.py`:

```python
"""Detect when the on-disk index is too divergent from HEAD to update incrementally."""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

from repolens.util.hashing import content_hash


def _commit_distance(repo: Path, base: str, head: str) -> int | None:
    """Number of commits in `base..head` (or None if not reachable)."""
    try:
        result = subprocess.run(
            ["git", "rev-list", "--count", f"{base}..{head}"],
            cwd=repo, check=True, capture_output=True, text=True,
        )
        return int(result.stdout.strip())
    except (subprocess.CalledProcessError, ValueError):
        return None


def _commit_exists(repo: Path, sha: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", sha],
        cwd=repo, check=False, capture_output=True,
    )
    return result.returncode == 0


def _sampled_content_hash_mismatch(
    conn: sqlite3.Connection,
    repo_root: Path,
    sample_size: int,
) -> bool:
    """Return True when sampled indexed symbols no longer match the working tree.

    Heuristic: pick a few indexed symbols at random; for each, slice the symbol's
    byte range out of the current file on disk and recompute its content_hash.
    If a clear majority diverge from the stored hash, the index is drifted from
    the working tree and a full rebuild is the safe choice.
    """
    rows = conn.execute(
        """
        SELECT f.path AS path,
               s.content_hash AS stored_hash,
               s.byte_start AS byte_start,
               s.byte_end AS byte_end
        FROM files f
        JOIN symbols s ON s.file_id = f.id
        ORDER BY RANDOM() LIMIT ?
        """,
        (sample_size,),
    ).fetchall()
    if not rows:
        return False
    mismatches = 0
    for r in rows:
        abs_path = repo_root / r["path"]
        if not abs_path.exists():
            mismatches += 1
            continue
        try:
            file_bytes = abs_path.read_bytes()
        except OSError:
            mismatches += 1
            continue
        # The byte range may now be out of bounds (file shrank) — that itself
        # is a drift signal.
        if r["byte_end"] > len(file_bytes):
            mismatches += 1
            continue
        slice_bytes = file_bytes[r["byte_start"]: r["byte_end"]]
        slice_text = slice_bytes.decode("utf-8", errors="replace")
        if content_hash(slice_text) != r["stored_hash"]:
            mismatches += 1
    return mismatches > len(rows) // 2


def is_drifted(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_indexed: str,
    head: str,
    jump_horizon: int = 10,
    sample_size: int = 5,
) -> bool:
    """Return True if the index can't be incrementally updated from `last_indexed`."""
    if not _commit_exists(repo_root, last_indexed):
        return True
    if last_indexed == head:
        # Nothing to drift to; only worry about working-tree mutation.
        if _sampled_content_hash_mismatch(conn, repo_root, sample_size):
            return True
        return False
    distance = _commit_distance(repo_root, last_indexed, head)
    if distance is None:
        # last_indexed is not an ancestor of head (force-push, branch swap, etc.)
        return True
    if distance > jump_horizon:
        return True
    if _sampled_content_hash_mismatch(conn, repo_root, sample_size):
        return True
    return False
```

- [ ] **Step 7.4: Run tests; verify pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_drift.py -v`
Expected: 4 passed.

If `test_drift_when_content_hash_mismatches` fails because the heuristic is too lax, increase the sensitivity by checking whether the stored hash equals a freshly-computed hash of the WHOLE file (the path written entirely) rather than substring-matching:

```python
# Alternative stricter check: the stored symbol's content_hash should equal
# content_hash of SOME slice of the current file. If we cheaply recompute
# the file's whole content_hash and it doesn't contain that exact 64-char
# digest, we treat it as drift. (False positives possible on legitimate
# minor edits — that's acceptable: the worst-case fallback is a full rebuild.)
```

If you adjust the implementation, retest.

- [ ] **Step 7.5: Commit**

```bash
.venv/Scripts/python.exe -m ruff check src/repolens/incremental tests/incremental
git add src/repolens/incremental/drift.py tests/incremental/test_drift.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(incremental): drift detection (jump horizon + content_hash sampling)"
```

---

## Task 8: Incremental reindex orchestrator

**Files:**
- Create: `src/repolens/incremental/reindex.py`
- Create: `tests/incremental/test_reindex.py`

This module is the public face of incremental updates. Given a `repo_root` + `db_path`, it: (1) reads `last_indexed_commit`, (2) checks for drift, (3) computes the diff + reverse-deps, (4) applies an in-place update inside one SQLite transaction.

- [ ] **Step 8.1: Write the failing tests**

Create `tests/incremental/test_reindex.py`:

```python
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from repolens.incremental.reindex import IncrementalResult, incremental_reindex
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import open_store
from repolens.util.git import head_commit_hash


def _git_commit(repo: Path, msg: str) -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )
    return head_commit_hash(repo)


def _full_reindex(repo: Path) -> Path:
    db = repo / ".repolens" / "index.db"
    full_reindex(repo_root=repo, db_path=db, commit_hash=head_commit_hash(repo))
    return db


def test_incremental_picks_up_modified_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    # Modify pkg/auth.py and add a brand-new function.
    p = repo / "pkg" / "auth.py"
    p.write_text(p.read_text() + "\n\ndef brand_new() -> int:\n    return 42\n")
    new_head = _git_commit(repo, "add brand_new")

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert isinstance(res, IncrementalResult)
    assert res.full_rebuild is False
    assert "pkg/auth.py" in res.reindexed_files

    conn = open_store(db)
    try:
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.brand_new",),
        ).fetchall()
        assert len(rows) == 1
        meta_v = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta_v["value"] == new_head
        # commit_history was appended.
        n_hist = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n_hist >= 1
    finally:
        conn.close()


def test_incremental_handles_deleted_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    (repo / "pkg" / "db.py").unlink()
    _git_commit(repo, "delete db")

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is False
    assert "pkg/db.py" in res.deleted_files

    conn = open_store(db)
    try:
        rows = conn.execute(
            "SELECT path FROM files WHERE path = 'pkg/db.py'"
        ).fetchall()
        assert rows == []
        # Symbols defined in pkg/db.py should also be gone.
        rows = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.db.%'"
        ).fetchall()
        assert rows == []
    finally:
        conn.close()


def test_incremental_falls_back_to_full_on_drift(
    git_python_repo: Callable[[], Path],
):
    repo = git_python_repo()
    db = _full_reindex(repo)

    # Simulate drift: corrupt the recorded last_indexed_commit so it doesn't
    # exist in the repo. incremental_reindex must detect and rebuild.
    conn = open_store(db)
    conn.execute(
        "UPDATE meta SET value=? WHERE key='last_indexed_commit'",
        ("f" * 40,),
    )
    conn.commit()
    conn.close()

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is True

    conn = open_store(db)
    try:
        meta_v = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        assert meta_v["value"] == head_commit_hash(repo)
    finally:
        conn.close()


def test_incremental_no_op_when_already_at_head(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    res = incremental_reindex(repo_root=repo, db_path=db)
    assert res.full_rebuild is False
    assert res.reindexed_files == set()
    assert res.deleted_files == set()
```

- [ ] **Step 8.2: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_reindex.py -v`
Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 8.3: Implement the orchestrator**

Create `src/repolens/incremental/reindex.py`:

```python
"""Drive an incremental update of the L1 index from the last indexed commit to HEAD."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from repolens.incremental.diff import DiffEntry, diff_files_between
from repolens.incremental.drift import is_drifted
from repolens.incremental.reverse_deps import compute_reverse_deps
from repolens.indexer.orchestrator import full_reindex
from repolens.indexer.pipeline import index_one_file
from repolens.store.connection import open_store
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
)
from repolens.util.git import head_commit_hash
from repolens.walker.walker import EXTENSION_TO_LANGUAGE


@dataclass
class IncrementalResult:
    full_rebuild: bool
    reindexed_files: set[str] = field(default_factory=set)
    deleted_files: set[str] = field(default_factory=set)
    elapsed_seconds: float = 0.0


def _classify_changes(entries: list[DiffEntry]) -> tuple[set[str], set[str]]:
    """Return (changed_or_added_or_renamed_paths, deleted_or_old_rename_paths)."""
    changed: set[str] = set()
    deleted: set[str] = set()
    for e in entries:
        if e.status in ("A", "M", "T"):
            changed.add(e.path)
        elif e.status == "D":
            deleted.add(e.path)
        elif e.status in ("R", "C"):
            changed.add(e.path)
            if e.old_path is not None:
                deleted.add(e.old_path)
    return changed, deleted


def _language_for(path: str) -> str | None:
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return EXTENSION_TO_LANGUAGE.get(suffix)


def incremental_reindex(
    *,
    repo_root: Path,
    db_path: Path,
) -> IncrementalResult:
    """Update the index in-place from `meta.last_indexed_commit` to HEAD.

    Falls back to `full_reindex` when drift is detected, when no
    `last_indexed_commit` is recorded, or when the database doesn't exist.
    """
    t0 = time.monotonic()
    head = head_commit_hash(repo_root)
    if head is None:
        raise RuntimeError(f"{repo_root} is not a git repository")

    if not db_path.exists():
        full_reindex(repo_root=repo_root, db_path=db_path, commit_hash=head)
        with open_store(db_path) as conn:
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
            conn.commit()
        return IncrementalResult(full_rebuild=True, elapsed_seconds=time.monotonic() - t0)

    conn = open_store(db_path)
    try:
        last_row = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        last_indexed = last_row["value"] if last_row else None
    finally:
        conn.close()

    if last_indexed is None:
        full_reindex(repo_root=repo_root, db_path=db_path, commit_hash=head)
        with open_store(db_path) as conn:
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
            conn.commit()
        return IncrementalResult(full_rebuild=True, elapsed_seconds=time.monotonic() - t0)

    # Drift check before doing anything destructive.
    conn = open_store(db_path)
    try:
        drifted = is_drifted(
            conn, repo_root=repo_root, last_indexed=last_indexed, head=head
        )
    finally:
        conn.close()
    if drifted:
        full_reindex(repo_root=repo_root, db_path=db_path, commit_hash=head)
        with open_store(db_path) as conn:
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
            conn.commit()
        return IncrementalResult(full_rebuild=True, elapsed_seconds=time.monotonic() - t0)

    # Compute the diff. If no changes, just bump commit_history and return.
    entries = diff_files_between(repo_root, last_indexed, head)
    if not entries and last_indexed == head:
        with open_store(db_path) as conn:
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
            conn.commit()
        return IncrementalResult(full_rebuild=False, elapsed_seconds=time.monotonic() - t0)

    changed, deleted = _classify_changes(entries)

    conn = open_store(db_path)
    try:
        deps = compute_reverse_deps(conn, changed_files=changed | deleted)
    finally:
        conn.close()

    # The set of files we will reparse: everything in deps that still exists
    # (deleted files are not reparsed; they're just dropped from the index).
    reparse: set[str] = {p for p in deps if p not in deleted and (repo_root / p).exists()}

    conn = open_store(db_path)
    try:
        with conn:
            # Step 1: drop deleted + reparse files entirely from the index.
            for path in deleted:
                delete_file_and_all_records(conn, path=path)
            for path in reparse:
                delete_file_and_all_records(conn, path=path)

            # Step 2: re-parse + insert each reparse-target file.
            symbol_id_by_qname: dict[str, int] = {}
            results = []
            for path in sorted(reparse):
                language = _language_for(path)
                if language is None:
                    continue
                result = index_one_file(
                    repo_root=repo_root,
                    abs_path=repo_root / path,
                    language=language,
                )
                results.append(result)
                if result.error and not result.symbols:
                    conn.execute(
                        "INSERT INTO errors (occurred_at, file_path, error_type, message, traceback)"
                        " VALUES (strftime('%s','now'), ?, ?, ?, NULL)",
                        (result.path, "parse", result.error),
                    )
                    continue
                fid = insert_file(
                    conn, path=result.path, language=result.language, commit_hash=head,
                )
                for s in result.symbols:
                    sid = insert_symbol(
                        conn,
                        file_id=fid, name=s.name, qualified_name=s.qualified_name,
                        kind=s.kind, signature=s.signature,
                        byte_start=s.byte_start, byte_end=s.byte_end,
                        line_start=s.line_start, line_end=s.line_end,
                        content_hash=s.content_hash, commit_hash=head,
                        is_public=s.is_public, resolution="full",
                    )
                    symbol_id_by_qname.setdefault(s.qualified_name, sid)
                for imp in result.imports:
                    insert_import(
                        conn, file_id=fid,
                        module=imp.module, imported_name=imp.imported_name, alias=imp.alias,
                    )

            # Step 3: re-link calls in the just-reparsed files.
            # Existing-callee lookups also pull from rows that survived this tx
            # (i.e., callees in unchanged files). We refresh the qname→id map
            # with all known symbols, not just newly inserted ones.
            full_map_rows = conn.execute(
                "SELECT id, qualified_name FROM symbols"
            ).fetchall()
            full_map = {r["qualified_name"]: r["id"] for r in full_map_rows}

            for r in results:
                for c in r.calls:
                    caller_id = full_map.get(c.caller_qname)
                    if caller_id is None:
                        continue
                    callee_id = full_map.get(c.callee_qname) if c.callee_qname else None
                    insert_call(
                        conn, caller_id=caller_id,
                        callee_id=callee_id, callee_name=c.callee_name,
                        byte_start=c.byte_start, byte_end=c.byte_end,
                    )

            set_meta(conn, "last_indexed_commit", head)
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
    finally:
        conn.close()

    return IncrementalResult(
        full_rebuild=False,
        reindexed_files=reparse,
        deleted_files=deleted,
        elapsed_seconds=time.monotonic() - t0,
    )
```

- [ ] **Step 8.4: Run tests; verify pass**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/incremental/test_reindex.py -v`
Expected: 4 passed.

- [ ] **Step 8.5: Commit**

```bash
.venv/Scripts/python.exe -m ruff check src/repolens/incremental tests/incremental
git add src/repolens/incremental/reindex.py tests/incremental/test_reindex.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(incremental): incremental_reindex orchestrator with drift fallback"
```

---

## Task 9: `repolens reindex` CLI

**Files:**
- Create: `src/repolens/cli/reindex.py`
- Create: `tests/cli/test_reindex.py`
- Modify: `src/repolens/cli/main.py` (register new command)

The CLI surface for incremental updates. `repolens reindex` runs the incremental flow; `--rebuild` forces a full reindex; `--include-dirty` is reserved (no-op for v1; documented for future).

- [ ] **Step 9.1: Write the failing tests**

Create `tests/cli/test_reindex.py`:

```python
import subprocess
from collections.abc import Callable
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli


def _git_commit(repo: Path, msg: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg],
        cwd=repo, check=True, capture_output=True,
    )


def test_reindex_after_init_picks_up_changes(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    runner = CliRunner()
    res_init = runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    assert res_init.exit_code == 0, res_init.output

    (repo / "pkg" / "auth.py").write_text(
        (repo / "pkg" / "auth.py").read_text()
        + "\n\ndef tacked_on() -> int:\n    return 7\n"
    )
    _git_commit(repo, "add tacked_on")

    res = runner.invoke(cli, ["reindex", "--repo", str(repo)])
    assert res.exit_code == 0, res.output
    assert "1 files reindexed" in res.output or "files reindexed" in res.output


def test_reindex_rebuild_flag_does_full(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    res = runner.invoke(cli, ["reindex", "--repo", str(repo), "--rebuild"])
    assert res.exit_code == 0
    assert "full rebuild" in res.output.lower()


def test_reindex_errors_on_non_git(tmp_path: Path):
    runner = CliRunner()
    res = runner.invoke(cli, ["reindex", "--repo", str(tmp_path)])
    assert res.exit_code != 0
    assert "git" in res.output.lower()
```

- [ ] **Step 9.2: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/cli/test_reindex.py -v`
Expected: 3 failures (`reindex` command not yet registered, `--no-hooks` unknown).

(`--no-hooks` is added in Task 10; for now the failures are simply because both flags don't exist.)

- [ ] **Step 9.3: Create the reindex CLI module**

Create `src/repolens/cli/reindex.py`:

```python
"""`repolens reindex` — incremental or full reindex."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.incremental.reindex import incremental_reindex
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import SchemaTooNewError
from repolens.util.git import head_commit_hash


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--rebuild", is_flag=True, default=False,
                  help="Force a full rebuild instead of an incremental update.")
    @click.option("--include-dirty", is_flag=True, default=False,
                  help="(reserved; not yet implemented in v1) include uncommitted changes.")
    def reindex(repo: str, rebuild: bool, include_dirty: bool) -> None:
        """Update the index incrementally (or fully with --rebuild)."""
        repo_path = Path(repo).resolve()
        commit = head_commit_hash(repo_path)
        if commit is None:
            raise click.ClickException(
                f"{repo_path} is not a git repository (or has no commits)."
            )
        db_path = repo_path / ".repolens" / "index.db"

        if include_dirty:
            click.echo("note: --include-dirty is reserved for a future release; ignored.")

        if rebuild:
            t0 = time.monotonic()
            full_reindex(repo_root=repo_path, db_path=db_path, commit_hash=commit)
            click.echo(f"full rebuild: done in {time.monotonic() - t0:.1f}s")
            return

        try:
            result = incremental_reindex(repo_root=repo_path, db_path=db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e

        if result.full_rebuild:
            click.echo(
                f"full rebuild (drift or first run): done in {result.elapsed_seconds:.1f}s"
            )
        else:
            click.echo(
                f"incremental: {len(result.reindexed_files)} files reindexed, "
                f"{len(result.deleted_files)} dropped, in {result.elapsed_seconds:.2f}s"
            )
```

- [ ] **Step 9.4: Wire it into `cli/main.py`**

Replace `src/repolens/cli/main.py` with:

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
from repolens.cli.version import register as _register_version  # noqa: E402

_register_version(cli)
_register_init(cli)
_register_doctor(cli)
_register_reindex(cli)
```

- [ ] **Step 9.5: Run tests (Task 10 will fix the `--no-hooks` failures, but the rebuild + non-git ones should pass now)**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/cli/test_reindex.py::test_reindex_rebuild_flag_does_full tests/cli/test_reindex.py::test_reindex_errors_on_non_git -v`
Expected: 2 passed.

The first test (`test_reindex_after_init_picks_up_changes`) will pass after Task 10 adds `--no-hooks`. Don't worry about it failing here.

- [ ] **Step 9.6: Commit**

```bash
.venv/Scripts/python.exe -m ruff check src/repolens/cli tests/cli
git add src/repolens/cli/reindex.py src/repolens/cli/main.py tests/cli/test_reindex.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(cli): 'repolens reindex' (incremental, --rebuild, --include-dirty)"
```

---

## Task 10: Git-hooks installer

**Files:**
- Create: `src/repolens/hooks/__init__.py`
- Create: `src/repolens/hooks/install.py`
- Create: `tests/hooks/__init__.py`
- Create: `tests/hooks/test_install.py`

Three hooks (post-commit, post-merge, post-checkout) all run a non-blocking `python -m repolens reindex` so the index stays current. The installer is idempotent: each hook script is wrapped in a sentinel comment block so we can update or remove our additions without clobbering user content.

- [ ] **Step 10.1: Create empty packages**

```bash
cd "D:/project_something"
mkdir src/repolens/hooks tests/hooks
type nul > src/repolens/hooks/__init__.py
type nul > tests/hooks/__init__.py
```

- [ ] **Step 10.2: Write the failing tests**

Create `tests/hooks/test_install.py`:

```python
import os
import stat
import subprocess
from pathlib import Path

import pytest

from repolens.hooks.install import (
    HOOK_NAMES,
    install_hooks,
    uninstall_hooks,
)


def _git_init(target: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)


def test_install_creates_each_hook(tmp_path: Path):
    _git_init(tmp_path)
    install_hooks(tmp_path)
    for name in HOOK_NAMES:
        p = tmp_path / ".git" / "hooks" / name
        assert p.exists(), f"hook missing: {name}"
        body = p.read_text()
        assert "REPOLENS_HOOK_MARKER" in body
        assert "repolens" in body


def test_install_is_idempotent(tmp_path: Path):
    _git_init(tmp_path)
    install_hooks(tmp_path)
    body_first = (tmp_path / ".git" / "hooks" / "post-commit").read_text()
    install_hooks(tmp_path)
    body_second = (tmp_path / ".git" / "hooks" / "post-commit").read_text()
    assert body_first == body_second  # No duplication on re-install.


def test_install_preserves_existing_user_hook(tmp_path: Path):
    _git_init(tmp_path)
    p = tmp_path / ".git" / "hooks" / "post-commit"
    p.write_text("#!/bin/sh\necho 'user hook ran'\n")
    if os.name != "nt":
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    install_hooks(tmp_path)
    body = p.read_text()
    assert "echo 'user hook ran'" in body  # User content preserved.
    assert "REPOLENS_HOOK_MARKER" in body  # Our block appended.


def test_uninstall_removes_only_our_block(tmp_path: Path):
    _git_init(tmp_path)
    p = tmp_path / ".git" / "hooks" / "post-commit"
    p.write_text("#!/bin/sh\necho 'user hook ran'\n")
    install_hooks(tmp_path)
    uninstall_hooks(tmp_path)
    body = p.read_text()
    assert "echo 'user hook ran'" in body
    assert "REPOLENS_HOOK_MARKER" not in body


def test_install_errors_on_non_git_dir(tmp_path: Path):
    # No `git init` performed.
    with pytest.raises(RuntimeError):
        install_hooks(tmp_path)
```

- [ ] **Step 10.3: Run tests; verify failure**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/hooks/test_install.py -v`
Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 10.4: Implement the installer**

Create `src/repolens/hooks/install.py`:

```python
"""Install/uninstall idempotent git hooks for automatic reindexing."""
from __future__ import annotations

import os
import stat
from pathlib import Path

HOOK_NAMES: tuple[str, ...] = ("post-commit", "post-merge", "post-checkout")

_MARKER_BEGIN = "# >>> REPOLENS_HOOK_MARKER >>>"
_MARKER_END = "# <<< REPOLENS_HOOK_MARKER <<<"

_HOOK_BODY = (
    f"{_MARKER_BEGIN}\n"
    "# Auto-installed by `repolens init`. Edit the markers to remove. Non-blocking.\n"
    "python -m repolens reindex >/dev/null 2>&1 || true\n"
    f"{_MARKER_END}\n"
)


def _hooks_dir(repo: Path) -> Path:
    git_dir = repo / ".git"
    if not git_dir.exists():
        raise RuntimeError(f"{repo} is not a git repository (no .git directory)")
    return git_dir / "hooks"


def _strip_existing_block(content: str) -> str:
    """Remove any existing REPOLENS_HOOK_MARKER block (and a trailing newline)."""
    out_lines: list[str] = []
    skipping = False
    for line in content.splitlines(keepends=False):
        if line.strip() == _MARKER_BEGIN:
            skipping = True
            continue
        if skipping and line.strip() == _MARKER_END:
            skipping = False
            continue
        if skipping:
            continue
        out_lines.append(line)
    rebuilt = "\n".join(out_lines)
    if content.endswith("\n") and rebuilt and not rebuilt.endswith("\n"):
        rebuilt += "\n"
    return rebuilt


def install_hooks(repo: Path) -> None:
    """Install (or refresh) repolens hooks. Idempotent.

    Preserves any pre-existing user content in the hook file; only the
    REPOLENS_HOOK_MARKER block is overwritten. New hook files get a `#!/bin/sh`
    shebang and are made executable (chmod +x on Unix).
    """
    hooks = _hooks_dir(repo)
    hooks.mkdir(parents=True, exist_ok=True)
    for name in HOOK_NAMES:
        path = hooks / name
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        cleaned = _strip_existing_block(existing) if existing else ""
        if not cleaned.strip():
            new_content = "#!/bin/sh\n" + _HOOK_BODY
        else:
            sep = "" if cleaned.endswith("\n") else "\n"
            new_content = cleaned + sep + _HOOK_BODY
        path.write_text(new_content, encoding="utf-8")
        if os.name != "nt":
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def uninstall_hooks(repo: Path) -> None:
    """Remove only the REPOLENS_HOOK_MARKER block from each hook file.

    User-authored content is preserved. Files that become empty after removal
    are deleted; files that retained content are kept.
    """
    hooks = _hooks_dir(repo)
    for name in HOOK_NAMES:
        path = hooks / name
        if not path.exists():
            continue
        existing = path.read_text(encoding="utf-8")
        cleaned = _strip_existing_block(existing).rstrip()
        if not cleaned or cleaned == "#!/bin/sh":
            path.unlink()
        else:
            path.write_text(cleaned + "\n", encoding="utf-8")
```

- [ ] **Step 10.5: Wire `--no-hooks` into `repolens init`**

Replace `src/repolens/cli/init.py` with:

```python
"""`repolens init` — build the L1 index."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.hooks.install import install_hooks
from repolens.indexer.orchestrator import full_reindex
from repolens.store.connection import SchemaTooNewError, open_store
from repolens.util.git import head_commit_hash


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--no-hooks", is_flag=True, default=False,
                  help="Skip installing git hooks (post-commit/post-merge/post-checkout).")
    def init(repo: str, no_hooks: bool) -> None:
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

        try:
            conn = open_store(db_path)
        except SchemaTooNewError as e:
            raise click.ClickException(str(e)) from e
        try:
            n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            n_symbols = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            n_calls = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        finally:
            conn.close()

        click.echo(f"  {n_files} files indexed, {n_symbols} symbols, {n_calls} call edges")
        click.echo(f"  done in {elapsed:.1f}s -> {db_path}")

        if no_hooks:
            click.echo("  hooks: skipped (--no-hooks)")
        else:
            install_hooks(repo_path)
            click.echo("  hooks: installed (post-commit, post-merge, post-checkout)")
```

- [ ] **Step 10.6: Run tests**

Run all touched suites:

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -m pytest tests/hooks tests/cli/test_init.py tests/cli/test_reindex.py -v
```

Expected: 5 + 2 + 3 = 10 passed.

- [ ] **Step 10.7: Commit**

```bash
.venv/Scripts/python.exe -m ruff check src tests
git add src/repolens/hooks src/repolens/cli/init.py tests/hooks
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(hooks): idempotent git-hook installer + 'repolens init' --no-hooks"
```

---

## Task 11: Existing `test_init` updates for hook installation

**Files:**
- Modify: `tests/cli/test_init.py`

The Plan-01 init test asserts the index is built; it now also runs in the default-hooks-on path. Add a focused test that hooks ARE installed by default, and that `--no-hooks` skips.

- [ ] **Step 11.1: Append two tests to `tests/cli/test_init.py`**

```python
from repolens.hooks.install import HOOK_NAMES


def test_init_installs_hooks_by_default(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny_default_hooks"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work)])
    assert result.exit_code == 0
    for name in HOOK_NAMES:
        assert (work / ".git" / "hooks" / name).exists()


def test_init_no_hooks_flag_skips_install(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "tiny_skip_hooks"
    shutil.copytree(tiny_repo_path, work)
    _git_init_repo(work)

    runner = CliRunner()
    result = runner.invoke(cli, ["init", "--repo", str(work), "--no-hooks"])
    assert result.exit_code == 0
    for name in HOOK_NAMES:
        assert not (work / ".git" / "hooks" / name).exists()
```

- [ ] **Step 11.2: Run + verify**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/cli/test_init.py -v`
Expected: 4 passed (2 existing + 2 new).

- [ ] **Step 11.3: Commit**

```bash
git add tests/cli/test_init.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(cli): assert init installs hooks by default + --no-hooks skips"
```

---

## Task 12: End-to-end incremental test

**Files:**
- Create: `tests/integration/test_incremental_e2e.py`

The integration test exercises the full loop: init → make changes → fire post-commit hook (in-process) → assert index reflects the change.

- [ ] **Step 12.1: Write the test**

Create `tests/integration/test_incremental_e2e.py`:

```python
"""End-to-end: init → modify → commit → reindex → assert index updated."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )


@pytest.mark.integration
def test_incremental_picks_up_new_function(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "incr"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")

    runner = CliRunner()
    res = runner.invoke(cli, ["init", "--repo", str(work)])
    assert res.exit_code == 0, res.output

    # Modify pkg/auth.py to add a new function.
    auth = work / "pkg" / "auth.py"
    auth.write_text(auth.read_text() + "\n\ndef shiny() -> int:\n    return 1\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "add shiny")

    res2 = runner.invoke(cli, ["reindex", "--repo", str(work)])
    assert res2.exit_code == 0, res2.output

    conn = open_store(work / ".repolens" / "index.db")
    try:
        row = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name = ?",
            ("pkg.auth.shiny",),
        ).fetchone()
        assert row is not None, "new symbol not picked up by incremental reindex"
        n_hist = conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0]
        assert n_hist >= 1
    finally:
        conn.close()


@pytest.mark.integration
def test_incremental_handles_rename(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "incr_rename"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")

    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work)])

    (work / "pkg" / "db.py").rename(work / "pkg" / "store.py")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "rename db -> store")

    runner.invoke(cli, ["reindex", "--repo", str(work)])

    conn = open_store(work / ".repolens" / "index.db")
    try:
        # Old qnames gone.
        old = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.db.%'"
        ).fetchall()
        assert old == []
        # New qnames present.
        new = conn.execute(
            "SELECT qualified_name FROM symbols WHERE qualified_name LIKE 'pkg.store.%'"
        ).fetchall()
        assert new
    finally:
        conn.close()
```

- [ ] **Step 12.2: Run + verify**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest tests/integration/test_incremental_e2e.py -v -m integration`
Expected: 2 passed.

- [ ] **Step 12.3: Run the FULL suite**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest -v 2>&1 | tail -5`
Expected: every test passes, no collection errors.

- [ ] **Step 12.4: Run the full suite with coverage**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m pytest --cov=src/repolens --cov-report=term-missing 2>&1 | tail -25`
Expected: total coverage ≥ 85%; new modules (`incremental/`, `hooks/`) ≥ 85% each.

- [ ] **Step 12.5: Run ruff**

Run: `cd D:/project_something && .venv/Scripts/python.exe -m ruff check src tests`
Expected: clean.

- [ ] **Step 12.6: Commit**

```bash
git add tests/integration/test_incremental_e2e.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test: end-to-end incremental reindex covering modify + rename"
```

---

## Task 13: README — Plan 02 milestone notes

**Files:**
- Modify: `D:/project_something/README.md`

- [ ] **Step 13.1: Replace README contents with**

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 02 (incremental reindex + git hooks) complete. See [docs/plans](docs/plans).

## Try it (developer install)

```bash
git clone <this repo>
cd project_something
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # Windows
# or:                  source .venv/bin/activate && pip install -e ".[dev]"   # Unix
.venv/Scripts/python.exe -m pytest                     # full suite should pass
```

## Index and keep a Python repository up to date

```bash
cd /path/to/your/python/repo
python -m repolens init        # builds .repolens/index.db; installs git hooks
# ... edit and commit normally ...
python -m repolens doctor      # report stats; hooks reindex automatically on commit
python -m repolens reindex     # manual incremental update (also runs after rebase/reset)
python -m repolens reindex --rebuild   # force a full rebuild
```

If you don't want git hooks, pass `--no-hooks` to `repolens init` and run `repolens reindex` yourself.

## Roadmap

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | done | diff-driven updates, post-commit hooks |
| 03 — MCP server + 7 tools | upcoming | AI consumption surface |
| 04 — L2 lazy semantic cache + delta computer | upcoming | Ollama-backed summaries |
| 05 — L3 embeddings (deferred to v2 if needed) | deferred | conceptual queries via FTS5 in v1 |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
```

- [ ] **Step 13.2: Commit**

```bash
git add README.md
git -c user.email=aniru@local -c user.name=Aniru commit -m "docs: README updated for Plan 02 milestone"
```

---

## Task 14: Dogfooding — run incremental reindex against repolens itself

**Files:** none modified — diagnostic only.

The Plan-01 dogfooding caught the `src/`-layout qname bug. Repeat the same exercise for Plan 02: build, mutate, commit, incrementally reindex, spot-check.

- [ ] **Step 14.1: Run `init` against the repo**

```bash
cd "D:/project_something"
rm -rf .repolens
.venv/Scripts/python.exe -m repolens init --repo .
```

Expected: builds index, installs hooks (`.git/hooks/post-commit` etc. now contain a `REPOLENS_HOOK_MARKER` block).

- [ ] **Step 14.2: Make a small commit and confirm the hook fires**

```bash
echo "# touch" >> README.md
git add README.md
git -c user.email=aniru@local -c user.name=Aniru commit -m "test: dogfood touch"
```

The hook will run silently (`>/dev/null 2>&1 || true`). Verify the index updated:

```bash
.venv/Scripts/python.exe -m repolens doctor --repo . | head -3
```

Expected: `last_indexed_commit` matches the newly created commit's SHA. Compare against `git rev-parse HEAD`.

- [ ] **Step 14.3: Manually re-run incremental and confirm no work**

```bash
.venv/Scripts/python.exe -m repolens reindex --repo .
```

Expected: `incremental: 0 files reindexed, 0 dropped, in <small>s` (or similar — already at HEAD).

- [ ] **Step 14.4: Make a real Python change**

```bash
.venv/Scripts/python.exe -c "
from pathlib import Path
p = Path('src/repolens/util/__init__.py')
p.write_text('# dogfood marker\n')
"
git add src/repolens/util/__init__.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test: dogfood mutate"
```

The hook fires. Then:

```bash
.venv/Scripts/python.exe -c "
import sqlite3
conn = sqlite3.connect('.repolens/index.db')
conn.row_factory = sqlite3.Row
row = conn.execute('SELECT value FROM meta WHERE key=?', ('last_indexed_commit',)).fetchone()
print('last_indexed_commit:', row['value'])
import subprocess
print('git HEAD          :', subprocess.run(['git','rev-parse','HEAD'], capture_output=True, text=True).stdout.strip())
"
```

Expected: both values match.

- [ ] **Step 14.5: Force drift via `git reset --hard`**

```bash
git reset --hard HEAD~3
.venv/Scripts/python.exe -m repolens reindex --repo .
```

Expected: output mentions "full rebuild (drift...)". Index now matches the older commit. Then revert:

```bash
git reset --hard <ORIGINAL_HEAD_SHA>
.venv/Scripts/python.exe -m repolens reindex --repo .
```

(Use the SHA from `.git/ORIG_HEAD` or your shell history.) Expected: another full rebuild.

- [ ] **Step 14.6: Document findings**

If any bugs are discovered during 14.1–14.5, file a fix-up commit on this branch BEFORE proceeding to Task 15. If everything works cleanly, write a one-line "dogfooding clean" note in the commit message of the next change.

---

## Plan 02 — Done

After Task 14, you should have:
- 14 tasks completed, ~30+ commits.
- New modules: `incremental/`, `hooks/`, `cli/reindex.py`.
- Schema bumped to v2 with a forward migration that doesn't force users to rebuild.
- All Plan 01 tests still pass; ~25–30 new tests added.
- `python -m repolens reindex` works end-to-end on a real repo, including modify, delete, and rename cases.
- Git hooks fire on every commit, keeping the index live without user action.
- Drift detection correctly falls back to `full_reindex` on `git reset --hard` / `rebase`.

**What ships at end of Plan 02:** the user can `repolens init`, then never run another repolens command — the index stays current automatically. Hooks are non-blocking (commit speed unaffected). The `commit_history` table is now populated, ready for the `changes_since` MCP tool that Plan 03 will expose.

**What's still deferred:** all MCP server code (Plan 03), all LLM/Ollama usage (Plan 04), all benchmark code (Plan 06).
