# repolens — Plan 05: Structural Delta Computer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade `changes_since` from file-level diffs to the **rich structural delta** the spec promises: added/removed symbols, renames (content_hash match across qnames), signature changes, added/removed call edges. Completes the flagship "AI memory across commits" pitch.

**Architecture:** Persist per-commit snapshots of (symbol, call edge) state in two new tables (`symbol_snapshots`, `call_snapshots`), keyed by commit_hash. Snapshots are written on every reindex and pruned with the `commit_history` rolling window (N=200 commits). A new `delta/` module diffs two snapshots into a `StructuralDelta` value. `changes_since` returns the rich delta when both endpoint commits are in snapshots; otherwise falls back to the Plan-03 file-level delta.

**Honest v1 limitation — rename detection.** Because `content_hash` is computed over the entire function body INCLUDING the `def name(...)` header line, a pure in-place rename like `def authenticate()` → `def check_credentials()` changes the content_hash and shows up as `[removed authenticate] + [added check_credentials]` rather than as a rename. The heuristic CORRECTLY catches **file moves and refactors that preserve the function content** (e.g., cutting a function from one file and pasting it into another). True in-place renames are a v2 fix that requires adding a separate `body_hash` column excluding the def line. The README documents this.

**Tech Stack:** Same as Plans 01-04 — Python 3.11+, SQLite, pydantic, MCP SDK, tests via pytest.

---

## File Structure (created or modified by this plan)

```
src/repolens/
├── store/
│   ├── schema.py                  [MODIFIED] bump to v5; add symbol_snapshots + call_snapshots
│   ├── connection.py              [MODIFIED] register v4→v5 migration
│   └── writes.py                  [MODIFIED] add write_symbol_snapshots / write_call_snapshots / prune_snapshots; modify append_commit_history to cascade
├── delta/                         [NEW]
│   ├── __init__.py
│   └── compute.py                 diff two snapshot sets → StructuralDelta
├── indexer/
│   └── orchestrator.py            [MODIFIED] call snapshot writers in full_reindex tx
├── incremental/
│   └── reindex.py                 [MODIFIED] call snapshot writers in incremental_reindex tx
└── server/
    ├── types.py                   [MODIFIED] extend ChangesDelta with rich fields
    └── tools/
        └── changes_since.py       [MODIFIED] use delta computer when both endpoints in snapshots

tests/
├── store/
│   ├── test_schema.py             [MODIFIED] assert v5 tables
│   ├── test_connection.py         [MODIFIED] migration v4→v5 test
│   └── test_writes.py             [MODIFIED] snapshot helpers + prune
├── delta/                         [NEW]
│   ├── __init__.py
│   └── test_compute.py            unit tests for diff logic (synthetic snapshot sets)
├── indexer/
│   └── test_orchestrator.py       [MODIFIED] full_reindex writes snapshots
├── incremental/
│   └── test_reindex.py            [MODIFIED] incremental_reindex writes snapshots
├── server/
│   └── test_changes_since.py      [MODIFIED] rich delta path
└── integration/
    └── test_rich_changes_since_e2e.py  [NEW]
```

**Total task count:** 12.

---

## Task 1: Schema v5 — `symbol_snapshots` + `call_snapshots` tables

**Files:**
- Modify: `src/repolens/store/schema.py`
- Modify: `src/repolens/store/connection.py`
- Modify: `tests/store/test_schema.py`
- Modify: `tests/store/test_connection.py`

Two new tables. Both keyed on `commit_hash`. Indexed for both "all rows in commit X" and "all rows where some-field = Y" access.

- [ ] **Step 1.1: Add failing tests**

Append to `tests/store/test_schema.py`:

```python
def test_symbol_snapshots_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='symbol_snapshots'"
    ).fetchall()
    assert rows


def test_call_snapshots_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='call_snapshots'"
    ).fetchall()
    assert rows


def test_schema_version_is_5():
    assert SCHEMA_VERSION == 5
```

Append to `tests/store/test_connection.py`:

```python
def test_open_migrates_v4_to_v5(tmp_db_path: Path):
    """A db at schema_version=4 should auto-migrate to 5 (adds snapshot tables)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '4');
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
        for table in ("symbol_snapshots", "call_snapshots"):
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE name=?", (table,)
            ).fetchall()
            assert len(rows) == 1, f"missing {table} after v4→v5 migration"
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()
```

Also: any existing `test_schema_version_is_4` will fail after the version bump. **DELETE that test** if it exists (the new `test_schema_version_is_5` supersedes it).

- [ ] **Step 1.2: Run + verify failure**

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -m pytest tests/store -v 2>&1 | tail -10
```

Expected: new failures.

- [ ] **Step 1.3: Bump schema + add tables**

In `src/repolens/store/schema.py`:
- Change `SCHEMA_VERSION = 4` to `SCHEMA_VERSION = 5`.
- Insert these statements into `SCHEMA_STATEMENTS` IMMEDIATELY BEFORE the final `INSERT OR REPLACE INTO meta` line:

```python
    """
    CREATE TABLE IF NOT EXISTS symbol_snapshots (
        commit_hash    TEXT NOT NULL,
        qualified_name TEXT NOT NULL,
        content_hash   TEXT NOT NULL,
        signature      TEXT,
        file_path      TEXT NOT NULL,
        kind           TEXT NOT NULL,
        is_public      INTEGER NOT NULL,
        PRIMARY KEY (commit_hash, qualified_name)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_snap_commit ON symbol_snapshots(commit_hash);",
    "CREATE INDEX IF NOT EXISTS idx_snap_qname ON symbol_snapshots(qualified_name);",
    "CREATE INDEX IF NOT EXISTS idx_snap_content_hash ON symbol_snapshots(content_hash);",
    """
    CREATE TABLE IF NOT EXISTS call_snapshots (
        commit_hash   TEXT NOT NULL,
        caller_qname  TEXT NOT NULL,
        callee_qname  TEXT NOT NULL,
        PRIMARY KEY (commit_hash, caller_qname, callee_qname)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_callsnap_commit ON call_snapshots(commit_hash);",
```

- [ ] **Step 1.4: Add v4→v5 migration**

In `src/repolens/store/connection.py`, add the `4:` entry to `_MIGRATIONS`:

```python
    4: [
        """
        CREATE TABLE IF NOT EXISTS symbol_snapshots (
            commit_hash    TEXT NOT NULL,
            qualified_name TEXT NOT NULL,
            content_hash   TEXT NOT NULL,
            signature      TEXT,
            file_path      TEXT NOT NULL,
            kind           TEXT NOT NULL,
            is_public      INTEGER NOT NULL,
            PRIMARY KEY (commit_hash, qualified_name)
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_snap_commit ON symbol_snapshots(commit_hash);",
        "CREATE INDEX IF NOT EXISTS idx_snap_qname ON symbol_snapshots(qualified_name);",
        "CREATE INDEX IF NOT EXISTS idx_snap_content_hash ON symbol_snapshots(content_hash);",
        """
        CREATE TABLE IF NOT EXISTS call_snapshots (
            commit_hash   TEXT NOT NULL,
            caller_qname  TEXT NOT NULL,
            callee_qname  TEXT NOT NULL,
            PRIMARY KEY (commit_hash, caller_qname, callee_qname)
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_callsnap_commit ON call_snapshots(commit_hash);",
    ],
```

- [ ] **Step 1.5: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/store -v 2>&1 | tail -10
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/store tests/store
git add src/repolens/store/schema.py src/repolens/store/connection.py tests/store/test_schema.py tests/store/test_connection.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): schema v5 — symbol_snapshots + call_snapshots + v4→v5 migration"
```

---

## Task 2: Snapshot write + prune helpers

**Files:**
- Modify: `src/repolens/store/writes.py`
- Modify: `tests/store/test_writes.py`

Three functions:
1. `write_symbol_snapshots(conn, *, commit_hash)` — captures the CURRENT symbols table as a snapshot under `commit_hash`. Idempotent (REPLACE).
2. `write_call_snapshots(conn, *, commit_hash)` — captures the CURRENT calls table (resolved only).
3. Modify `append_commit_history` to cascade-delete snapshots for evicted commits.

- [ ] **Step 2.1: Add failing tests**

Append to `tests/store/test_writes.py`:

```python
from repolens.store.writes import (
    write_call_snapshots,
    write_symbol_snapshots,
)


def test_write_symbol_snapshots_captures_current_symbols(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature="def foo()",
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="c" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        write_symbol_snapshots(conn, commit_hash="a" * 40)

        row = conn.execute(
            "SELECT * FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            ("a" * 40, "x.foo"),
        ).fetchone()
        assert row is not None
        assert row["content_hash"] == "c" * 64
        assert row["signature"] == "def foo()"
        assert row["file_path"] == "x.py"
        assert row["kind"] == "function"
        assert row["is_public"] == 1
    finally:
        conn.close()


def test_write_symbol_snapshots_is_idempotent(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        insert_symbol(
            conn, file_id=fid, name="foo", qualified_name="x.foo",
            kind="function", signature=None,
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="c" * 64, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        write_symbol_snapshots(conn, commit_hash="a" * 40)
        write_symbol_snapshots(conn, commit_hash="a" * 40)  # second call shouldn't error

        n = conn.execute(
            "SELECT COUNT(*) FROM symbol_snapshots WHERE commit_hash=?", ("a" * 40,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()


def test_write_call_snapshots_captures_resolved_calls_only(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        fid = insert_file(conn, path="x.py", language="python", commit_hash="a" * 40)
        sid_a = insert_symbol(
            conn, file_id=fid, name="a", qualified_name="x.a",
            kind="function", signature=None,
            byte_start=0, byte_end=10, line_start=1, line_end=1,
            content_hash="aa" * 32, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        sid_b = insert_symbol(
            conn, file_id=fid, name="b", qualified_name="x.b",
            kind="function", signature=None,
            byte_start=10, byte_end=20, line_start=2, line_end=2,
            content_hash="bb" * 32, commit_hash="a" * 40,
            is_public=True, resolution="full",
        )
        # Resolved call a → b.
        insert_call(conn, caller_id=sid_a, callee_id=sid_b, callee_name="b",
                    byte_start=5, byte_end=8)
        # Unresolved call a → external_thing.
        insert_call(conn, caller_id=sid_a, callee_id=None,
                    callee_name="external_thing", byte_start=6, byte_end=9)

        write_call_snapshots(conn, commit_hash="a" * 40)

        rows = conn.execute(
            "SELECT caller_qname, callee_qname FROM call_snapshots WHERE commit_hash=?",
            ("a" * 40,),
        ).fetchall()
        pairs = {(r["caller_qname"], r["callee_qname"]) for r in rows}
        assert ("x.a", "x.b") in pairs
        # Unresolved calls (callee_id=NULL) are NOT in the snapshot.
        assert len(pairs) == 1
    finally:
        conn.close()


def test_append_commit_history_cascades_snapshot_eviction(tmp_db_path: Path):
    """When commit_history evicts a row, that commit's snapshots must go too."""
    conn = open_store(tmp_db_path)
    try:
        # Seed snapshots for 5 commits.
        for i in range(5):
            ch = f"{i:040x}"
            conn.execute(
                "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
                "signature, file_path, kind, is_public) VALUES (?, 'q', 'h', NULL, 'p', 'function', 1)",
                (ch,),
            )
            conn.execute(
                "INSERT INTO call_snapshots(commit_hash, caller_qname, callee_qname) "
                "VALUES (?, 'x.a', 'x.b')",
                (ch,),
            )
            append_commit_history(conn, commit_hash=ch, indexed_at=i)
        # Force eviction by exceeding the cap.
        from repolens.store.writes import COMMIT_HISTORY_CAP
        # Insert beyond cap to force at least one eviction.
        for i in range(5, COMMIT_HISTORY_CAP + 3):
            ch = f"{i:040x}"
            append_commit_history(conn, commit_hash=ch, indexed_at=i)
        # The earliest commits (0, 1, 2) should have been evicted from commit_history
        # AND from snapshots.
        for i in range(3):
            ch = f"{i:040x}"
            sym = conn.execute(
                "SELECT 1 FROM symbol_snapshots WHERE commit_hash=?", (ch,)
            ).fetchone()
            calls = conn.execute(
                "SELECT 1 FROM call_snapshots WHERE commit_hash=?", (ch,)
            ).fetchone()
            assert sym is None, f"symbol_snapshots for {ch} not evicted"
            assert calls is None, f"call_snapshots for {ch} not evicted"
    finally:
        conn.close()
```

- [ ] **Step 2.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v 2>&1 | tail -10
```

Expected: 4 new failures.

- [ ] **Step 2.3: Implement helpers**

Append to `src/repolens/store/writes.py`:

```python
def write_symbol_snapshots(conn: sqlite3.Connection, *, commit_hash: str) -> None:
    """Capture the current `symbols` table as a snapshot under `commit_hash`.

    Idempotent — re-running for the same commit replaces existing rows.
    """
    # Clear any existing snapshot for this commit so we don't leave stale rows
    # (e.g., a symbol that existed in a partial run but is gone now).
    conn.execute("DELETE FROM symbol_snapshots WHERE commit_hash = ?", (commit_hash,))
    conn.execute(
        """
        INSERT INTO symbol_snapshots
            (commit_hash, qualified_name, content_hash, signature,
             file_path, kind, is_public)
        SELECT ?, s.qualified_name, s.content_hash, s.signature,
               f.path, s.kind, s.is_public
        FROM symbols s
        JOIN files f ON f.id = s.file_id
        """,
        (commit_hash,),
    )


def write_call_snapshots(conn: sqlite3.Connection, *, commit_hash: str) -> None:
    """Capture the current `calls` table (resolved edges only) under `commit_hash`."""
    conn.execute("DELETE FROM call_snapshots WHERE commit_hash = ?", (commit_hash,))
    conn.execute(
        """
        INSERT INTO call_snapshots (commit_hash, caller_qname, callee_qname)
        SELECT DISTINCT ?, caller.qualified_name, callee.qualified_name
        FROM calls c
        JOIN symbols caller ON caller.id = c.caller_id
        JOIN symbols callee ON callee.id = c.callee_id
        WHERE c.callee_id IS NOT NULL
        """,
        (commit_hash,),
    )
```

Then **REPLACE** the existing `append_commit_history` function with this version that cascades:

```python
def append_commit_history(
    conn: sqlite3.Connection,
    *,
    commit_hash: str,
    indexed_at: int,
) -> None:
    """Append `commit_hash` to the rolling commit-history window.

    - If `commit_hash` already exists, updates `indexed_at` in place.
    - Caps the table at COMMIT_HISTORY_CAP rows (oldest evicted by `seq`).
    - When rows are evicted, the matching `symbol_snapshots` and
      `call_snapshots` rows for those commits are also removed so storage
      doesn't grow unbounded.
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
        evicted_rows = conn.execute(
            "SELECT commit_hash FROM commit_history ORDER BY seq ASC LIMIT ?",
            (excess,),
        ).fetchall()
        evicted = [r["commit_hash"] for r in evicted_rows]
        # Drop the evicted commits from snapshots first (FK-style cascade).
        for ch in evicted:
            conn.execute("DELETE FROM symbol_snapshots WHERE commit_hash = ?", (ch,))
            conn.execute("DELETE FROM call_snapshots WHERE commit_hash = ?", (ch,))
        conn.execute(
            "DELETE FROM commit_history WHERE seq IN ("
            "  SELECT seq FROM commit_history ORDER BY seq ASC LIMIT ?"
            ")",
            (excess,),
        )
```

- [ ] **Step 2.4: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v 2>&1 | tail -10
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/store tests/store
git add src/repolens/store/writes.py tests/store/test_writes.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): snapshot writers + commit_history cascades evictions to snapshots"
```

---

## Task 3: Wire snapshot writes into `full_reindex`

**Files:**
- Modify: `src/repolens/indexer/orchestrator.py`
- Modify: `tests/indexer/test_orchestrator.py`

After all symbols + calls are inserted (Plan-01 logic), capture them as a snapshot under the just-indexed commit_hash.

- [ ] **Step 3.1: Add failing test**

Append to `tests/indexer/test_orchestrator.py`:

```python
def test_full_reindex_writes_snapshots(tiny_repo_path: Path, tmp_db_path: Path):
    """full_reindex must capture the just-indexed state into snapshot tables."""
    full_reindex(
        repo_root=tiny_repo_path, db_path=tmp_db_path, commit_hash="b" + "0" * 39,
    )
    conn = open_store(tmp_db_path)
    try:
        n_sym = conn.execute(
            "SELECT COUNT(*) FROM symbol_snapshots WHERE commit_hash=?",
            ("b" + "0" * 39,),
        ).fetchone()[0]
        assert n_sym > 0, "no symbol snapshots written"
        # main.login_view should be in the snapshot.
        row = conn.execute(
            "SELECT * FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            ("b" + "0" * 39, "main.login_view"),
        ).fetchone()
        assert row is not None
        assert row["file_path"] == "main.py"
        # And there should be call snapshots for login_view → authenticate.
        call_rows = conn.execute(
            "SELECT * FROM call_snapshots WHERE commit_hash=? AND caller_qname=?",
            ("b" + "0" * 39, "main.login_view"),
        ).fetchall()
        assert any(
            (r["callee_qname"] or "").endswith("authenticate") for r in call_rows
        )
    finally:
        conn.close()
```

- [ ] **Step 3.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/indexer/test_orchestrator.py::test_full_reindex_writes_snapshots -v
```

Expected: 1 failure (snapshot tables empty).

- [ ] **Step 3.3: Wire snapshots into `full_reindex`**

In `src/repolens/indexer/orchestrator.py`, update the import block to add `write_call_snapshots` and `write_symbol_snapshots`:

```python
from repolens.store.writes import (
    append_commit_history,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
    write_call_snapshots,
    write_symbol_snapshots,
)
```

Find the line inside `full_reindex` where it does `append_commit_history(conn, commit_hash=commit_hash, indexed_at=int(time.time()))`. IMMEDIATELY BEFORE that line, add:

```python
            # Capture this commit's symbol + call state for future delta queries.
            write_symbol_snapshots(conn, commit_hash=commit_hash)
            write_call_snapshots(conn, commit_hash=commit_hash)
```

(The snapshot writers must come BEFORE `append_commit_history` because the cascade-eviction in `append_commit_history` might prune older snapshots — that's fine, we want the freshly-written snapshot for the new commit to stick.)

- [ ] **Step 3.4: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/indexer/test_orchestrator.py -v 2>&1 | tail -10
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/indexer tests/indexer
git add src/repolens/indexer/orchestrator.py tests/indexer/test_orchestrator.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(indexer): full_reindex captures symbol + call snapshots per commit"
```

---

## Task 4: Wire snapshot writes into `incremental_reindex`

**Files:**
- Modify: `src/repolens/incremental/reindex.py`
- Modify: `tests/incremental/test_reindex.py`

Same idea: after the incremental update finishes, capture the new state under the new HEAD commit_hash.

- [ ] **Step 4.1: Add failing test**

Append to `tests/incremental/test_reindex.py`:

```python
def test_incremental_reindex_writes_snapshots(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    db = _full_reindex(repo)

    # Mutate + commit.
    (repo / "pkg" / "auth.py").write_text(
        (repo / "pkg" / "auth.py").read_text()
        + "\n\ndef snapped() -> int:\n    return 7\n"
    )
    new_head = _git_commit(repo, "add snapped")

    incremental_reindex(repo_root=repo, db_path=db)

    conn = open_store(db)
    try:
        # Snapshot of new commit includes the new symbol.
        row = conn.execute(
            "SELECT 1 FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.snapped"),
        ).fetchone()
        assert row is not None
    finally:
        conn.close()
```

- [ ] **Step 4.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/incremental/test_reindex.py::test_incremental_reindex_writes_snapshots -v
```

Expected: 1 failure.

- [ ] **Step 4.3: Wire snapshots into `incremental_reindex`**

In `src/repolens/incremental/reindex.py`:

Update the import block to include the snapshot writers:

```python
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
    write_call_snapshots,
    write_symbol_snapshots,
)
```

Find the line inside the main `with conn:` block where the function does `set_meta(conn, "last_indexed_commit", head)`. IMMEDIATELY AFTER that line (and BEFORE `append_commit_history`), add:

```python
            write_symbol_snapshots(conn, commit_hash=head)
            write_call_snapshots(conn, commit_hash=head)
```

Also do the same in `_do_full_rebuild` — `full_reindex` already writes snapshots after Task 3, so `_do_full_rebuild` automatically benefits. No change needed there.

The "no-op when no entries and already at head" branch and "no-op when same commit" branch also need snapshot writes for the current head. To keep it minimal, find each `append_commit_history` call inside `incremental_reindex` and ensure snapshots are written for `head` before it. The simplest version: add a small helper at the top of `reindex.py`:

```python
def _capture_snapshot(conn: sqlite3.Connection, *, commit_hash: str) -> None:
    """Write symbol + call snapshots for `commit_hash`. Idempotent."""
    write_symbol_snapshots(conn, commit_hash=commit_hash)
    write_call_snapshots(conn, commit_hash=commit_hash)
```

Then in EACH place where `append_commit_history(conn, commit_hash=head, ...)` (or `commit_hash=commit_hash`) is called, IMMEDIATELY BEFORE it call `_capture_snapshot(conn, commit_hash=<same>)`.

Walk through `reindex.py` and find every `append_commit_history` call. There should be 3-4 of them across the no-op / no-diff / rebuild / normal paths. Prepend the snapshot call to each.

- [ ] **Step 4.4: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/incremental -v 2>&1 | tail -10
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/incremental tests/incremental
git add src/repolens/incremental/reindex.py tests/incremental/test_reindex.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(incremental): capture snapshots on every incremental_reindex path"
```

---

## Task 5: Delta types

**Files:**
- Modify: `src/repolens/server/types.py`
- Modify: `tests/server/test_types.py`

Extend `ChangesDelta` with the rich fields. Add new types: `SymbolRename`, `SignatureChange`, `EdgeChange`.

- [ ] **Step 5.1: Add failing tests**

Append to `tests/server/test_types.py`:

```python
from repolens.server.types import (
    EdgeChange,
    SignatureChange,
    SymbolRename,
)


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
    # New rich fields must default to empty lists for backward compat.
    assert cd.renames == []
    assert cd.signature_changes == []
    assert cd.added_edges == []
    assert cd.removed_edges == []
    assert cd.removed_symbols == []
```

- [ ] **Step 5.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_types.py -v
```

Expected: 4 new failures.

- [ ] **Step 5.3: Extend types**

In `src/repolens/server/types.py`, append these new model classes AFTER the existing `ChangesDelta`:

```python
class SymbolRename(BaseModel):
    model_config = _FROZEN
    from_qualified_name: str
    to_qualified_name: str
    content_hash: str  # the shared content_hash that paired the two symbols


class SignatureChange(BaseModel):
    model_config = _FROZEN
    qualified_name: str
    from_signature: str | None
    to_signature: str | None


class EdgeChange(BaseModel):
    model_config = _FROZEN
    caller_qualified_name: str
    callee_qualified_name: str
```

And **REPLACE** the existing `ChangesDelta` class with this expanded version:

```python
class ChangesDelta(BaseModel):
    model_config = _FROZEN
    kind: Literal["changes"] = "changes"
    from_commit: str
    to_commit: str

    # File-level (Plan-03 fallback path; also populated in rich path).
    added_files: list[str] = []
    modified_files: list[str] = []
    deleted_files: list[str] = []
    added_symbols: list[SymbolRef] = []

    # Rich structural delta (Plan-05 — populated when both endpoints are in
    # snapshots; empty lists in the file-level fallback path).
    removed_symbols: list[SymbolRef] = []
    renames: list[SymbolRename] = []
    signature_changes: list[SignatureChange] = []
    added_edges: list[EdgeChange] = []
    removed_edges: list[EdgeChange] = []
```

- [ ] **Step 5.4: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_types.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
git add src/repolens/server/types.py tests/server/test_types.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server/types): add SymbolRename/SignatureChange/EdgeChange + extend ChangesDelta"
```

---

## Task 6: Delta computer module

**Files:**
- Create: `src/repolens/delta/__init__.py`
- Create: `src/repolens/delta/compute.py`
- Create: `tests/delta/__init__.py`
- Create: `tests/delta/test_compute.py`

Pure function: given two commit_hashes and a DB connection, compute the rich diff.

Algorithm:
1. Fetch both snapshots' symbol rows: `{qname: SymbolSnapshotRow}` for from and to.
2. `added = to_set - from_set`, `removed = from_set - to_set`, `common = intersection`.
3. For each `common` qname: if `content_hash` differs, check `signature` — if signatures differ too, it's a `SignatureChange`. (If only content_hash differs but signature is the same, it's body-only — we don't surface that in v1.)
4. **Rename detection**: pair up (removed_qname, added_qname) pairs by matching `content_hash`. Build a map `content_hash → [removed_qnames]` and another `content_hash → [added_qnames]`; for each shared content_hash, pair up the lists (greedy, in order). Pair survivors become renames; remaining go to `added` / `removed` respectively.
5. Fetch both snapshots' call rows; compute added/removed edges.

- [ ] **Step 6.1: Create empty package files**

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -c "
from pathlib import Path
Path('src/repolens/delta').mkdir(parents=True, exist_ok=True)
Path('tests/delta').mkdir(parents=True, exist_ok=True)
Path('src/repolens/delta/__init__.py').touch()
Path('tests/delta/__init__.py').touch()
"
```

- [ ] **Step 6.2: Write failing tests**

Create `tests/delta/test_compute.py`:

```python
"""Unit tests for the delta computer. Seeds snapshot rows directly."""
from pathlib import Path

from repolens.delta.compute import compute_delta
from repolens.store.connection import open_store


def _seed_symbol_snapshot(
    conn,
    commit_hash,
    rows: list[dict],
) -> None:
    for r in rows:
        conn.execute(
            "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
            "signature, file_path, kind, is_public) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (commit_hash, r["qualified_name"], r["content_hash"], r.get("signature"),
             r["file_path"], r.get("kind", "function"), 1 if r.get("is_public", True) else 0),
        )
    conn.commit()


def _seed_call_snapshot(
    conn, commit_hash, edges: list[tuple[str, str]],
) -> None:
    for caller, callee in edges:
        conn.execute(
            "INSERT INTO call_snapshots(commit_hash, caller_qname, callee_qname) "
            "VALUES (?, ?, ?)",
            (commit_hash, caller, callee),
        )
    conn.commit()


def test_compute_delta_added_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
            {"qualified_name": "x.bar", "content_hash": "h2", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        added_qnames = {s["qualified_name"] for s in delta["added_symbols"]}
        assert "x.bar" in added_qnames
        assert delta["removed_symbols"] == []
        assert delta["renames"] == []
        assert delta["signature_changes"] == []


    finally:
        conn.close()


def test_compute_delta_removed_symbol(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
            {"qualified_name": "x.bar", "content_hash": "h2", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        removed_qnames = {s["qualified_name"] for s in delta["removed_symbols"]}
        assert "x.bar" in removed_qnames
        assert delta["added_symbols"] == []
    finally:
        conn.close()


def test_compute_delta_rename_via_content_hash_match(tmp_db_path: Path):
    """Same content_hash in both commits but different qnames → it's a rename."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.old_name", "content_hash": "samehash", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.new_name", "content_hash": "samehash", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert delta["added_symbols"] == []
        assert delta["removed_symbols"] == []
        assert len(delta["renames"]) == 1
        r = delta["renames"][0]
        assert r["from_qualified_name"] == "x.old_name"
        assert r["to_qualified_name"] == "x.new_name"
    finally:
        conn.close()


def test_compute_delta_signature_change(tmp_db_path: Path):
    """Same qname, different content_hash AND different signature → SignatureChange."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1",
             "signature": "def foo(a)", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h2",
             "signature": "def foo(a, b)", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert len(delta["signature_changes"]) == 1
        sc = delta["signature_changes"][0]
        assert sc["qualified_name"] == "x.foo"
        assert sc["from_signature"] == "def foo(a)"
        assert sc["to_signature"] == "def foo(a, b)"
    finally:
        conn.close()


def test_compute_delta_body_change_no_signature_change_not_surfaced(tmp_db_path: Path):
    """If only the body changed but signature didn't, we don't surface anything."""
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h1",
             "signature": "def foo()", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.foo", "content_hash": "h2",
             "signature": "def foo()", "file_path": "x.py"},
        ])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        assert delta["signature_changes"] == []
        assert delta["added_symbols"] == []
        assert delta["removed_symbols"] == []
    finally:
        conn.close()


def test_compute_delta_added_and_removed_edges(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        _seed_symbol_snapshot(conn, "a" * 40, [
            {"qualified_name": "x.f", "content_hash": "fh", "file_path": "x.py"},
            {"qualified_name": "x.g", "content_hash": "gh", "file_path": "x.py"},
            {"qualified_name": "x.h", "content_hash": "hh", "file_path": "x.py"},
        ])
        _seed_symbol_snapshot(conn, "b" * 40, [
            {"qualified_name": "x.f", "content_hash": "fh", "file_path": "x.py"},
            {"qualified_name": "x.g", "content_hash": "gh", "file_path": "x.py"},
            {"qualified_name": "x.h", "content_hash": "hh", "file_path": "x.py"},
        ])
        _seed_call_snapshot(conn, "a" * 40, [("x.f", "x.g")])
        _seed_call_snapshot(conn, "b" * 40, [("x.f", "x.h")])
        delta = compute_delta(conn, from_commit="a" * 40, to_commit="b" * 40)
        added = {(e["caller_qualified_name"], e["callee_qualified_name"])
                 for e in delta["added_edges"]}
        removed = {(e["caller_qualified_name"], e["callee_qualified_name"])
                   for e in delta["removed_edges"]}
        assert ("x.f", "x.h") in added
        assert ("x.f", "x.g") in removed
    finally:
        conn.close()
```

- [ ] **Step 6.3: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/delta -v
```

Expected: 6 errors / `ModuleNotFoundError`.

- [ ] **Step 6.4: Implement**

Create `src/repolens/delta/compute.py`:

```python
"""Diff two snapshot sets (symbol + call) into a structured delta.

Returns plain dicts so the caller can convert to whatever output type makes
sense (the MCP `changes_since` tool wraps them into pydantic models).
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict


def _load_symbol_snapshot(
    conn: sqlite3.Connection, commit_hash: str,
) -> dict[str, dict]:
    rows = conn.execute(
        """
        SELECT qualified_name, content_hash, signature, file_path, kind, is_public
        FROM symbol_snapshots WHERE commit_hash = ?
        """,
        (commit_hash,),
    ).fetchall()
    return {r["qualified_name"]: dict(r) for r in rows}


def _load_call_snapshot(
    conn: sqlite3.Connection, commit_hash: str,
) -> set[tuple[str, str]]:
    rows = conn.execute(
        "SELECT caller_qname, callee_qname FROM call_snapshots WHERE commit_hash = ?",
        (commit_hash,),
    ).fetchall()
    return {(r["caller_qname"], r["callee_qname"]) for r in rows}


def _pair_renames(
    removed: dict[str, dict],
    added: dict[str, dict],
) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    """Greedy rename detection by content_hash.

    Returns (renames, remaining_removed, remaining_added).
    """
    by_hash_removed: dict[str, list[str]] = defaultdict(list)
    for qname, row in removed.items():
        by_hash_removed[row["content_hash"]].append(qname)
    by_hash_added: dict[str, list[str]] = defaultdict(list)
    for qname, row in added.items():
        by_hash_added[row["content_hash"]].append(qname)

    renames: list[dict] = []
    rem_removed = dict(removed)
    rem_added = dict(added)

    for content_hash, removed_list in by_hash_removed.items():
        added_list = by_hash_added.get(content_hash, [])
        if not added_list:
            continue
        # Pair greedily up to min(len(removed_list), len(added_list))
        n = min(len(removed_list), len(added_list))
        for i in range(n):
            fr = removed_list[i]
            to = added_list[i]
            renames.append({
                "from_qualified_name": fr,
                "to_qualified_name": to,
                "content_hash": content_hash,
            })
            rem_removed.pop(fr, None)
            rem_added.pop(to, None)
    return renames, rem_removed, rem_added


def _symbol_dict_for(row: dict) -> dict:
    """Convert a snapshot row into the shape the caller wants for added/removed."""
    return {
        "qualified_name": row["qualified_name"],
        "content_hash": row["content_hash"],
        "signature": row.get("signature"),
        "file_path": row["file_path"],
        "kind": row.get("kind", "function"),
        "is_public": bool(row.get("is_public", True)),
    }


def compute_delta(
    conn: sqlite3.Connection,
    *,
    from_commit: str,
    to_commit: str,
) -> dict:
    """Compute the symbol + edge delta between two commit snapshots.

    Returns a dict with keys: added_symbols, removed_symbols, renames,
    signature_changes, added_edges, removed_edges.
    """
    from_syms = _load_symbol_snapshot(conn, from_commit)
    to_syms = _load_symbol_snapshot(conn, to_commit)

    from_qnames = set(from_syms.keys())
    to_qnames = set(to_syms.keys())

    added_qnames = to_qnames - from_qnames
    removed_qnames = from_qnames - to_qnames
    common_qnames = from_qnames & to_qnames

    # Signature changes for symbols that exist in both with different content.
    signature_changes: list[dict] = []
    for qname in common_qnames:
        fr = from_syms[qname]
        to = to_syms[qname]
        if fr["content_hash"] != to["content_hash"] and fr.get("signature") != to.get("signature"):
            signature_changes.append({
                "qualified_name": qname,
                "from_signature": fr.get("signature"),
                "to_signature": to.get("signature"),
            })

    added = {q: to_syms[q] for q in added_qnames}
    removed = {q: from_syms[q] for q in removed_qnames}

    renames, rem_removed, rem_added = _pair_renames(removed, added)

    added_edges_set = _load_call_snapshot(conn, to_commit) - _load_call_snapshot(conn, from_commit)
    removed_edges_set = _load_call_snapshot(conn, from_commit) - _load_call_snapshot(conn, to_commit)
    added_edges = [
        {"caller_qualified_name": c, "callee_qualified_name": e}
        for c, e in sorted(added_edges_set)
    ]
    removed_edges = [
        {"caller_qualified_name": c, "callee_qualified_name": e}
        for c, e in sorted(removed_edges_set)
    ]

    return {
        "added_symbols": [_symbol_dict_for(r) for r in rem_added.values()],
        "removed_symbols": [_symbol_dict_for(r) for r in rem_removed.values()],
        "renames": renames,
        "signature_changes": signature_changes,
        "added_edges": added_edges,
        "removed_edges": removed_edges,
    }
```

- [ ] **Step 6.5: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/delta -v
.venv/Scripts/python.exe -m ruff check src/repolens/delta tests/delta
git add src/repolens/delta/__init__.py src/repolens/delta/compute.py tests/delta/__init__.py tests/delta/test_compute.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(delta): structural delta computer (renames + signature changes + edges)"
```

Expected: 6 passed; ruff clean.

---

## Task 7: Update `changes_since` to use the delta computer

**Files:**
- Modify: `src/repolens/server/tools/changes_since.py`
- Modify: `tests/server/test_changes_since.py`

When both endpoint commits have snapshot rows, return the rich delta. Otherwise fall back to the Plan-03 file-level delta (already working).

- [ ] **Step 7.1: Add failing test**

Append to `tests/server/test_changes_since.py`:

```python
def test_changes_since_returns_rich_delta_for_signature_change(
    git_python_repo: Callable[[], Path],
):
    """When a signature changes, changes_since detects it as a SignatureChange.

    (Rename detection of in-place renames is a v2 fix — see plan docs. We test
    the reliably-working signature-change path here.)
    """
    from repolens.indexer.orchestrator import full_reindex

    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    cursor_commit = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=cursor_commit)

    # Modify the signature of `authenticate`: add a keyword-only arg.
    auth_file = repo / "pkg" / "auth.py"
    auth_file.write_text(auth_file.read_text().replace(
        "def authenticate(name: str, password: str) -> bool:",
        "def authenticate(name: str, password: str, *, audit: bool = False) -> bool:",
    ))
    _git_commit(repo, "add audit kwarg")
    incremental_reindex(repo_root=repo, db_path=db)

    conn = open_store(db)
    try:
        res = changes_since(conn, repo_root=repo, last_commit_hash=cursor_commit)
        assert isinstance(res, ChangesDelta)
        # Signature change for pkg.auth.authenticate must be present.
        sig_changes = {s.qualified_name for s in res.signature_changes}
        assert "pkg.auth.authenticate" in sig_changes, (
            f"no signature change detected; got: {sig_changes}"
        )
        # Find the specific change and verify both signatures captured.
        change = next(
            s for s in res.signature_changes
            if s.qualified_name == "pkg.auth.authenticate"
        )
        assert change.from_signature is not None
        assert change.to_signature is not None
        assert "audit" not in (change.from_signature or "")
        assert "audit" in (change.to_signature or "")
    finally:
        conn.close()


def test_changes_since_detects_content_hash_move_as_rename(
    git_python_repo: Callable[[], Path],
):
    """A function body that moves between qnames (same content_hash) IS a rename.

    Pure in-place renames change the def line and thus the content_hash —
    those are not detected as renames in v1. Here we test the case that DOES
    work: a content-preserving move via direct snapshot manipulation.
    """
    from repolens.indexer.orchestrator import full_reindex

    repo = git_python_repo()
    db = repo / ".repolens" / "index.db"
    cursor_commit = head_commit_hash(repo)
    full_reindex(repo_root=repo, db_path=db, commit_hash=cursor_commit)

    # Make a no-op commit so we have two snapshots to diff against.
    (repo / "MARKER").write_text("touch\n")
    _git_commit(repo, "marker")
    incremental_reindex(repo_root=repo, db_path=db)
    new_head = head_commit_hash(repo)

    # Synthesize a rename by editing the to-side snapshot directly:
    # the new commit's snapshot already has a copy of pkg.auth.authenticate;
    # rename it (drop the row, re-insert under a new qname with same content_hash).
    conn = open_store(db)
    try:
        target = conn.execute(
            "SELECT * FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.authenticate"),
        ).fetchone()
        assert target is not None
        conn.execute(
            "DELETE FROM symbol_snapshots WHERE commit_hash=? AND qualified_name=?",
            (new_head, "pkg.auth.authenticate"),
        )
        conn.execute(
            "INSERT INTO symbol_snapshots(commit_hash, qualified_name, content_hash, "
            "signature, file_path, kind, is_public) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (new_head, "pkg.auth.check_credentials", target["content_hash"],
             target["signature"], target["file_path"], target["kind"], target["is_public"]),
        )
        conn.commit()

        res = changes_since(conn, repo_root=repo, last_commit_hash=cursor_commit)
        assert isinstance(res, ChangesDelta)
        renames = {(r.from_qualified_name, r.to_qualified_name) for r in res.renames}
        assert ("pkg.auth.authenticate", "pkg.auth.check_credentials") in renames
    finally:
        conn.close()
```

- [ ] **Step 7.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_changes_since.py -v
```

Expected: 1 new failure.

- [ ] **Step 7.3: Update `changes_since`**

Replace `src/repolens/server/tools/changes_since.py` ENTIRELY with:

```python
"""`changes_since` — delta from a cursor commit to last_indexed_commit.

When BOTH endpoint commits have snapshot rows in `symbol_snapshots` /
`call_snapshots` (which Plan-05 writes on every reindex, capped by the
commit_history rolling window), returns the rich structural delta: rename
detection, signature changes, added/removed edges, added/removed symbols.

Otherwise (older cursor, or first run before Plan-05 was active), falls back
to the Plan-03 file-level delta (added/modified/deleted files plus the
currently-indexed symbols for added files).

On unknown cursor (not in commit_history): returns CursorUnknown with a
repo_overview fallback so the AI can re-anchor.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from repolens.delta.compute import compute_delta
from repolens.incremental.diff import diff_files_between
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.tools.repo_overview import repo_overview
from repolens.server.types import (
    ChangesDelta,
    CursorUnknown,
    EdgeChange,
    Provenance,
    SignatureChange,
    SymbolRef,
    SymbolRename,
)


def changes_since(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_commit_hash: str,
) -> ChangesDelta | CursorUnknown:
    """Return a delta from `last_commit_hash` to `meta.last_indexed_commit`."""
    head_row = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()
    head = head_row["value"] if head_row else None
    if head is None:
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

    in_history = conn.execute(
        "SELECT 1 FROM commit_history WHERE commit_hash = ?", (last_commit_hash,)
    ).fetchone() is not None
    if not in_history:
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

    # File-level diff first; we'll merge into the rich delta below.
    try:
        entries = diff_files_between(repo_root, last_commit_hash, head)
    except Exception:
        return CursorUnknown(
            current_head=head, reason="rebuilt", fallback=repo_overview(conn),
        )

    added_files: list[str] = []
    modified_files: list[str] = []
    deleted_files: list[str] = []
    for e in entries:
        if e.status == "A":
            added_files.append(e.path)
        elif e.status in ("M", "T"):
            modified_files.append(e.path)
        elif e.status == "D":
            deleted_files.append(e.path)
        elif e.status in ("R", "C"):
            added_files.append(e.path)
            if e.old_path is not None:
                deleted_files.append(e.old_path)

    # If both endpoints have snapshots, compute the rich structural delta.
    has_from = conn.execute(
        "SELECT 1 FROM symbol_snapshots WHERE commit_hash = ? LIMIT 1",
        (last_commit_hash,),
    ).fetchone() is not None
    has_to = conn.execute(
        "SELECT 1 FROM symbol_snapshots WHERE commit_hash = ? LIMIT 1",
        (head,),
    ).fetchone() is not None

    added_symbols_ref: list[SymbolRef] = []
    removed_symbols_ref: list[SymbolRef] = []
    renames: list[SymbolRename] = []
    signature_changes: list[SignatureChange] = []
    added_edges: list[EdgeChange] = []
    removed_edges: list[EdgeChange] = []

    if has_from and has_to:
        delta = compute_delta(conn, from_commit=last_commit_hash, to_commit=head)
        added_symbols_ref = [_snapshot_dict_to_symbol_ref(r, head) for r in delta["added_symbols"]]
        removed_symbols_ref = [
            _snapshot_dict_to_symbol_ref(r, last_commit_hash) for r in delta["removed_symbols"]
        ]
        renames = [SymbolRename(**r) for r in delta["renames"]]
        signature_changes = [SignatureChange(**s) for s in delta["signature_changes"]]
        added_edges = [EdgeChange(**e) for e in delta["added_edges"]]
        removed_edges = [EdgeChange(**e) for e in delta["removed_edges"]]
    else:
        # Plan-03 fallback: added_symbols from current state for added files.
        if added_files:
            placeholders = ",".join("?" * len(added_files))
            rows = conn.execute(
                f"""
                SELECT s.*, f.path AS path FROM symbols s
                JOIN files f ON f.id = s.file_id
                WHERE f.path IN ({placeholders})
                ORDER BY s.qualified_name LIMIT 200
                """,
                added_files,
            ).fetchall()
            added_symbols_ref = [_row_to_symbol_ref(r) for r in rows]

    return ChangesDelta(
        from_commit=last_commit_hash,
        to_commit=head,
        added_files=added_files,
        modified_files=modified_files,
        deleted_files=deleted_files,
        added_symbols=added_symbols_ref,
        removed_symbols=removed_symbols_ref,
        renames=renames,
        signature_changes=signature_changes,
        added_edges=added_edges,
        removed_edges=removed_edges,
    )


def _snapshot_dict_to_symbol_ref(d: dict, commit_hash: str) -> SymbolRef:
    """Convert a delta-computer symbol dict into a SymbolRef.

    Snapshot rows don't carry byte ranges or line numbers — those live in the
    current `symbols` table only. For removed symbols we provide best-effort
    provenance (zero byte range, commit_hash from the snapshot).
    """
    return SymbolRef(
        name=d["qualified_name"].rsplit(".", 1)[-1],
        qualified_name=d["qualified_name"],
        kind=d.get("kind", "function"),
        signature=d.get("signature"),
        is_public=bool(d.get("is_public", True)),
        resolution="full",
        provenance=Provenance(
            file=d.get("file_path", "?"),
            byte_start=0,
            byte_end=1,
            line_start=1,
            line_end=1,
            content_hash=d.get("content_hash", "0" * 64),
            commit_hash=commit_hash,
        ),
    )
```

- [ ] **Step 7.4: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_changes_since.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
git add src/repolens/server/tools/changes_since.py tests/server/test_changes_since.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server/changes_since): rich structural delta when snapshots are available"
```

---

## Task 8: Backfill — `repolens reindex --rebuild` re-anchors snapshots

**Files:**
- (no source code changes; this task is a verification + documentation step)

The `_do_full_rebuild` path in `incremental_reindex` already calls `full_reindex`, which after Task 3 writes snapshots. But existing v4 databases (pre-Plan-05) have NO snapshots for their current commit until the next reindex. Document this clearly: tell users to run `repolens reindex --rebuild` after upgrading to populate snapshots for HEAD.

- [ ] **Step 8.1: Add a regression test that confirms `repolens reindex --rebuild` populates snapshots**

Append to `tests/cli/test_reindex.py`:

```python
def test_reindex_rebuild_populates_snapshots(git_python_repo: Callable[[], Path]):
    """After --rebuild, both symbol and call snapshots exist for the current HEAD."""
    repo = git_python_repo()
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(repo), "--no-hooks"])
    res = runner.invoke(cli, ["reindex", "--repo", str(repo), "--rebuild"])
    assert res.exit_code == 0
    from repolens.store.connection import open_store
    from repolens.util.git import head_commit_hash
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        head = head_commit_hash(repo)
        n_sym = conn.execute(
            "SELECT COUNT(*) FROM symbol_snapshots WHERE commit_hash = ?", (head,)
        ).fetchone()[0]
        assert n_sym > 0
    finally:
        conn.close()
```

- [ ] **Step 8.2: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest tests/cli/test_reindex.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src tests
git add tests/cli/test_reindex.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(cli): assert reindex --rebuild populates snapshots for HEAD"
```

---

## Task 9: MCP integration test for rich `changes_since`

**Files:**
- Create: `tests/integration/test_rich_changes_since_e2e.py`

End-to-end: init → commit → rename → reindex → call `changes_since` over MCP → verify rich delta payload.

- [ ] **Step 9.1: Create the test**

Create `tests/integration/test_rich_changes_since_e2e.py`:

```python
"""End-to-end: rich changes_since delta surfaces through MCP."""
from __future__ import annotations

import json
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
async def test_changes_since_returns_signature_change(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "rich_delta"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, check=True,
        capture_output=True, text=True,
    )
    cursor = out.stdout.strip()

    # Change the signature of pkg.auth.authenticate by adding a kwarg.
    auth = work / "pkg" / "auth.py"
    auth.write_text(auth.read_text().replace(
        "def authenticate(name: str, password: str) -> bool:",
        "def authenticate(name: str, password: str, *, audit: bool = False) -> bool:",
    ))
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "add audit kwarg")
    subprocess.run(
        [sys.executable, "-m", "repolens", "reindex", "--repo", str(work)],
        check=True, capture_output=True,
    )

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work), "--no-l2"],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "changes_since", {"last_commit_hash": cursor},
            )
            text = result.content[0].text if result.content else ""
            payload = json.loads(text)
            sig_changes = payload.get("signature_changes") or []
            assert any(
                s["qualified_name"] == "pkg.auth.authenticate"
                and "audit" in (s.get("to_signature") or "")
                for s in sig_changes
            ), f"no signature change detected via MCP. payload: {payload}"
```

- [ ] **Step 9.2: Run the test**

```bash
.venv/Scripts/python.exe -m pytest tests/integration/test_rich_changes_since_e2e.py -v -m integration
```

Expected: 1 passed.

- [ ] **Step 9.3: Verify + commit**

```bash
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src tests
git add tests/integration/test_rich_changes_since_e2e.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(integration): rich changes_since rename detection over MCP"
```

---

## Task 10: README update + dogfooding diagnostic

**Files:**
- Modify: `D:/project_something/README.md`

- [ ] **Step 10.1: Update the README**

Replace `D:/project_something/README.md` with:

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 05 (structural delta computer) complete. See [docs/plans](docs/plans).

## Try it (developer install)

```bash
git clone <this repo>
cd project_something
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pytest
```

## Index, serve, and (optionally) populate the L2 semantic cache

```bash
cd /path/to/your/python/repo
python -m repolens init        # builds .repolens/index.db; installs git hooks
python -m repolens serve       # MCP stdio server
python -m repolens warm        # (optional) eagerly enqueue all symbols for L2 generation
```

If [Ollama](https://ollama.ai/) is running locally with the configured model
(default `qwen2.5:7b`), `repolens serve` populates L2 summaries on demand.
Without Ollama, the L2-dependent tools degrade gracefully.

### Rich `changes_since` deltas

When you ask the AI "what changed since commit X?", `changes_since` returns
**structural deltas**, not text diffs: added/removed symbols, signature
changes, added/removed call edges, and renames via content-hash matching
(detects moves and refactors that preserve function bodies). The rolling
window covers the last 200 reindexed commits; older cursors fall back to
file-level diffs with a `CursorUnknown` signal.

**v1 rename detection caveat:** content_hash is computed over the whole
function body including the `def` line, so a pure in-place rename like
`def foo()` → `def bar()` changes the content_hash and surfaces as
`[- foo, + bar]` rather than as a rename. Refactors that move functions
between files without changing their bodies ARE detected. True in-place
rename detection is a v2 fix (needs a separate body-only hash).

If you're upgrading from a Plan-04-or-earlier database, run
`python -m repolens reindex --rebuild` once to populate snapshots for the
current HEAD. Without this, the rich delta is only available between commits
both indexed after the upgrade.

## Hook up to Claude Desktop / Claude Code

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

Seven tools: `pinpoint`, `callers`, `compositional`, `conceptual`,
`changes_since`, `drill`, `repo_overview`.

## Roadmap

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | done | diff-driven updates, post-commit hooks |
| 03 — MCP server + 7 tools | done | AI consumption surface (FastMCP stdio) |
| 04 — L2 lazy semantic cache | done | Ollama-backed summaries, lazy generation |
| 05 — Structural delta computer | done | rich `changes_since` (renames + signature changes + edges) |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
```

- [ ] **Step 10.2: Commit**

```bash
git add README.md
git -c user.email=aniru@local -c user.name=Aniru commit -m "docs: README updated for Plan 05 milestone (rich changes_since)"
```

- [ ] **Step 10.3: Dogfooding diagnostic (controller will do this manually after task 10)**

The user/controller manually exercises:
1. `repolens init --repo .` on the repolens repo.
2. Make a renamed-function commit. Verify the rename appears in `changes_since`.
3. Make a signature-change commit. Verify it appears.
4. Reset 11+ commits and confirm `CursorUnknown` shows up correctly.

This isn't a code task — it's a manual sanity pass. Document any bugs in a fix-up commit.

---

## Plan 05 — Done

After Task 10, you should have:
- 10 commits.
- New modules: `delta/compute.py`, snapshot writers in `store/writes.py`.
- Schema bumped to v5; v4→v5 migration tested.
- Rich `changes_since` returns renames + signature changes + edges when snapshots exist for both endpoints.
- Backward-compatible: older cursors / pre-Plan-05 databases fall back to Plan-03 file-level deltas with no errors.
- Test count up to ~200; ruff clean.

**What ships at end of Plan 05:** the spec's flagship example works end-to-end. An AI agent calling `changes_since(cursor)` gets the structured delta described in the spec (`+ symbol`, `- edge`, `~ rename`, `~ signature`) rather than a file list.

**What's still deferred:** the benchmark (Plan 06) — the marketing artifact — and launch polish (Plan 07).
