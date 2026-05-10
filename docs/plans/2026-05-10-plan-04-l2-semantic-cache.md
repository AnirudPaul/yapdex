# repolens — Plan 04: L2 Lazy Semantic Cache

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Populate the L2 cache with LLM-generated structured summaries — closed-enum `role_tags`, free-text `summary`, `side_effects`, `confidence` — using a local Ollama instance, content-hash-keyed for cache reuse across commits. Lazy generation: tools enqueue requests on cache miss and return null instantly; a background worker drains the queue. The four tools that the spec describes as L1+L2 (`compositional`, `conceptual`, `drill@level=2`, `repo_overview`) gain their full v1 behavior. Ollama is optional: without it, every L2-dependent path falls back to Plan-03 behavior (no regression).

**Architecture:** A new `semantic/` package owns the L2 layer: `ollama.py` is a thin HTTP client; `prompt.py` builds and validates prompts; `generator.py` is the LLM caller with retry; `cache.py` is the read API; `queue.py` manages the persistent work queue; `worker.py` is the background drain loop. Schema bumps to v4 to add `semantic_cache`, `semantic_cache_fts`, and `l2_queue` tables. Tools update to query L2 first and gracefully fall through to L1 when L2 is empty (cache miss enqueues + returns null).

**Tech Stack:** Python 3.11+, `httpx` (transitive dep of mcp), Ollama HTTP API at `localhost:11434`, model defaults to `qwen2.5:7b` (overridable via env var). All HTTP calls are unit-testable via dependency injection — tests don't need a live Ollama.

---

## Plan-04 ↔ Plan-05 hand-off

This plan does NOT touch `changes_since` semantics. It still ships the file-level delta from Plan 03. Plan 05 (Structural delta computer) adds rename detection, signature-change tracking, and edge-add/remove tracking — but it depends on the L2 cache that Plan 04 builds (snapshot diffing uses content_hash equivalence, which L2 keys on).

## What Plan 04 explicitly does NOT do

- Does NOT install Ollama for the user — they install it themselves via `ollama serve` + `ollama pull qwen2.5:7b`.
- Does NOT call any cloud LLM. No API keys required, ever.
- Does NOT block tool calls on LLM latency. Misses always return immediately.
- Does NOT change `changes_since` (Plan 05's job).
- Does NOT add embeddings (deferred to post-v1).

---

## File Structure (created or modified by this plan)

```
src/repolens/
├── store/
│   ├── schema.py                  [MODIFIED] bump to v4; add semantic_cache, semantic_cache_fts, l2_queue
│   ├── connection.py              [MODIFIED] register v3→v4 migration
│   └── writes.py                  [MODIFIED] add upsert_semantic_cache, enqueue_l2, dequeue_l2
├── constants.py                   [NEW] ROLE_TAGS, SIDE_EFFECTS enums; default Ollama config
├── semantic/                      [NEW]
│   ├── __init__.py
│   ├── ollama.py                  HTTP client (request → JSON response)
│   ├── prompt.py                  build_prompt + parse_response (pydantic validation)
│   ├── generator.py               compose prompt → call ollama → validate → cache
│   ├── cache.py                   read API (lookup by content_hash)
│   ├── queue.py                   enqueue / dequeue / mark_failed
│   └── worker.py                  daemon thread that drains the queue
└── server/
    ├── tools/
    │   ├── compositional.py       [MODIFIED] role_tags filter via JOIN through semantic_cache
    │   ├── conceptual.py          [MODIFIED] prefer L2 FTS5; fall through to L1 FTS5
    │   ├── drill.py               [MODIFIED] level=2 returns L2 summary (or enqueues + null)
    │   └── repo_overview.py       [MODIFIED] framework_signals derived from aggregated role_tags
    └── app.py                     [MODIFIED] start L2 worker thread on serve
└── cli/
    └── warm.py                    [NEW] `repolens warm` — eagerly enqueue all symbols

tests/
├── store/
│   ├── test_schema.py             [MODIFIED] assert v4 tables exist
│   ├── test_connection.py         [MODIFIED] v3→v4 migration test
│   └── test_writes.py             [MODIFIED] semantic_cache + l2_queue helpers
├── semantic/                      [NEW]
│   ├── __init__.py
│   ├── test_ollama.py             HTTP client (mocked transport)
│   ├── test_prompt.py             build/parse round-trip
│   ├── test_generator.py          generator with mocked client
│   ├── test_cache.py              read API
│   ├── test_queue.py              enqueue/dequeue
│   └── test_worker.py             worker drains queue (mocked LLM)
├── server/
│   ├── test_compositional.py      [MODIFIED] role_tags now matches
│   ├── test_conceptual.py         [MODIFIED] L2 results outrank L1
│   ├── test_drill.py              [MODIFIED] level=2 returns summary when cached
│   └── test_repo_overview.py      [MODIFIED] framework_signals populated
├── cli/
│   └── test_warm.py               [NEW]
└── integration/
    └── test_l2_e2e.py             [NEW] full flow: serve → tool call → enqueue → worker fills → next call returns
```

**Total task count:** 14.

---

## Task 1: Constants — `ROLE_TAGS`, `SIDE_EFFECTS`, default Ollama config

**Files:**
- Create: `src/repolens/constants.py`
- Create: `tests/test_constants.py`

The closed enum is the foundation — every prompt, validator, and SQL query downstream references it.

- [ ] **Step 1.1: Write the failing test**

Create `tests/test_constants.py`:

```python
from repolens.constants import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    ROLE_TAGS,
    SIDE_EFFECTS,
)


def test_role_tags_is_closed_set_of_strings():
    assert isinstance(ROLE_TAGS, frozenset)
    assert all(isinstance(t, str) for t in ROLE_TAGS)
    assert "auth" in ROLE_TAGS
    assert "db_read" in ROLE_TAGS
    assert "http_handler" in ROLE_TAGS
    # Roughly 30 entries — the spec says ~30; this just guards against accidental loss.
    assert 25 <= len(ROLE_TAGS) <= 50


def test_role_tags_no_duplicates_and_lowercase():
    assert all(t == t.lower() for t in ROLE_TAGS)


def test_side_effects_is_closed_set():
    assert isinstance(SIDE_EFFECTS, frozenset)
    assert "db_read" in SIDE_EFFECTS
    assert "db_write" in SIDE_EFFECTS
    assert "network_io" in SIDE_EFFECTS


def test_default_ollama_config():
    assert DEFAULT_OLLAMA_URL.startswith("http://")
    assert ":11434" in DEFAULT_OLLAMA_URL
    assert ":" in DEFAULT_OLLAMA_MODEL  # "<model>:<tag>"
```

- [ ] **Step 1.2: Run; verify failure**

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -m pytest tests/test_constants.py -v
```

Expected: 4 errors / `ModuleNotFoundError`.

- [ ] **Step 1.3: Implement**

Create `src/repolens/constants.py`:

```python
"""Project-wide closed enums and default config values.

ROLE_TAGS is the source of truth for `compositional`'s role_tags filter and
the L2 cache's `role_tags` column. Adding a tag is a deliberate change that
requires updating the LLM prompt and any place that tests for specific tags.
"""
from __future__ import annotations

import os

# Closed-enum role tags. Values should be lowercase, snake_case, and stable.
# Adding a tag requires updating prompt.py's example in the prompt template.
ROLE_TAGS: frozenset[str] = frozenset({
    # Authentication / authorization
    "auth", "authz",
    # Input / output validators and serializers
    "validator", "parser", "serializer", "formatter",
    # HTTP and CLI surfaces
    "http_handler", "route_handler", "middleware", "cli_command",
    # Data access
    "db_read", "db_write", "cache",
    # Async / pipelines
    "queue_producer", "queue_consumer", "scheduler", "worker",
    # IO
    "file_io", "network_io",
    # Crypto
    "crypto",
    # Configuration / construction
    "config", "factory", "builder",
    # Logging / errors
    "error_handler", "logger",
    # Tests / fixtures
    "fixture", "test_helper",
    # Lifecycle
    "migration", "entry_point",
    # Catch-alls
    "internal_util",
})

# Side effects — used by the prompt to ask "what does this function touch?"
# Smaller, less judgmental than role_tags.
SIDE_EFFECTS: frozenset[str] = frozenset({
    "db_read", "db_write",
    "network_io", "file_io",
    "subprocess", "stdout", "stderr",
    "global_state",
})

# Default Ollama HTTP endpoint and model. Override via env vars.
# REPOLENS_OLLAMA_URL: full base URL, e.g. http://localhost:11434
# REPOLENS_OLLAMA_MODEL: model identifier passed to Ollama, e.g. qwen2.5:7b
DEFAULT_OLLAMA_URL: str = os.environ.get("REPOLENS_OLLAMA_URL", "http://localhost:11434")
DEFAULT_OLLAMA_MODEL: str = os.environ.get("REPOLENS_OLLAMA_MODEL", "qwen2.5:7b")
```

- [ ] **Step 1.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/test_constants.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/constants.py tests/test_constants.py
```

Expected: 4 passed; ruff clean.

- [ ] **Step 1.5: Commit**

```bash
git add src/repolens/constants.py tests/test_constants.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(constants): ROLE_TAGS / SIDE_EFFECTS enums + default Ollama config"
```

---

## Task 2: Schema v4 — `semantic_cache`, `semantic_cache_fts`, `l2_queue`

**Files:**
- Modify: `src/repolens/store/schema.py`
- Modify: `src/repolens/store/connection.py`
- Modify: `tests/store/test_schema.py`
- Modify: `tests/store/test_connection.py`

Three new tables: `semantic_cache` (the L2 store, content-hash-keyed), `semantic_cache_fts` (FTS5 over summaries for `conceptual`), `l2_queue` (work queue for the background worker).

- [ ] **Step 2.1: Add failing tests**

Append to `tests/store/test_schema.py`:

```python
def test_semantic_cache_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='semantic_cache'"
    ).fetchall()
    assert rows, "semantic_cache table not created"


def test_semantic_cache_fts_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='semantic_cache_fts'"
    ).fetchall()
    assert rows, "semantic_cache_fts virtual table not created"


def test_l2_queue_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='l2_queue'"
    ).fetchall()
    assert rows


def test_schema_version_is_4():
    assert SCHEMA_VERSION == 4
```

Append to `tests/store/test_connection.py`:

```python
def test_open_migrates_v3_to_v4(tmp_db_path: Path):
    """A db at schema_version=3 should auto-migrate to 4 (adds L2 tables)."""
    import sqlite3
    raw = sqlite3.connect(str(tmp_db_path))
    # Minimal v3 shape: meta + symbols (FTS5 in v2→v3 needs symbols table).
    raw.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta(key, value) VALUES('schema_version', '3');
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
        for table in ("semantic_cache", "semantic_cache_fts", "l2_queue"):
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE name=?", (table,)
            ).fetchall()
            assert len(rows) == 1, f"missing {table} after v3→v4 migration"
        v = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(v["value"]) == SCHEMA_VERSION
    finally:
        conn.close()
```

- [ ] **Step 2.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/store -v
```

Expected: 4 new failures.

- [ ] **Step 2.3: Bump schema and add tables**

In `src/repolens/store/schema.py`, change `SCHEMA_VERSION = 3` to `SCHEMA_VERSION = 4`. Insert these statements into `SCHEMA_STATEMENTS` IMMEDIATELY BEFORE the final `INSERT OR REPLACE INTO meta` line:

```python
    """
    CREATE TABLE IF NOT EXISTS semantic_cache (
        content_hash    TEXT PRIMARY KEY,
        summary         TEXT NOT NULL,
        role_tags       TEXT NOT NULL,                 -- JSON array of strings
        side_effects    TEXT,                          -- JSON array of strings
        confidence      REAL NOT NULL,                 -- 0..1
        generated_at    INTEGER NOT NULL,              -- unix timestamp
        generator_model TEXT NOT NULL                  -- e.g. "ollama:qwen2.5:7b"
    );
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS semantic_cache_fts USING fts5(
        summary,
        content='semantic_cache',
        content_rowid='rowid',
        tokenize='porter'
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS l2_queue (
        content_hash TEXT PRIMARY KEY,
        enqueued_at  INTEGER NOT NULL,
        attempts     INTEGER NOT NULL DEFAULT 0,
        last_error   TEXT
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_l2_queue_attempts ON l2_queue(attempts, enqueued_at);",
```

- [ ] **Step 2.4: Add v3→v4 migration**

In `src/repolens/store/connection.py`, add the `3:` entry to `_MIGRATIONS` (alongside existing `1:` and `2:`):

```python
    3: [
        """
        CREATE TABLE IF NOT EXISTS semantic_cache (
            content_hash    TEXT PRIMARY KEY,
            summary         TEXT NOT NULL,
            role_tags       TEXT NOT NULL,
            side_effects    TEXT,
            confidence      REAL NOT NULL,
            generated_at    INTEGER NOT NULL,
            generator_model TEXT NOT NULL
        );
        """,
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS semantic_cache_fts USING fts5(
            summary,
            content='semantic_cache',
            content_rowid='rowid',
            tokenize='porter'
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS l2_queue (
            content_hash TEXT PRIMARY KEY,
            enqueued_at  INTEGER NOT NULL,
            attempts     INTEGER NOT NULL DEFAULT 0,
            last_error   TEXT
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_l2_queue_attempts ON l2_queue(attempts, enqueued_at);",
    ],
```

- [ ] **Step 2.5: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/store -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/store tests/store
```

Expected: all green.

- [ ] **Step 2.6: Commit**

```bash
git add src/repolens/store/schema.py src/repolens/store/connection.py tests/store/test_schema.py tests/store/test_connection.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): schema v4 — semantic_cache + semantic_cache_fts + l2_queue (forward migration v3→v4)"
```

---

## Task 3: Store helpers — `upsert_semantic_cache`, queue ops

**Files:**
- Modify: `src/repolens/store/writes.py`
- Modify: `tests/store/test_writes.py`

Five new helpers: upsert L2 entry, enqueue, dequeue, mark_failed, get_pending_count.

- [ ] **Step 3.1: Append failing tests**

Append to `tests/store/test_writes.py`:

```python
import json

from repolens.store.writes import (
    dequeue_l2,
    enqueue_l2,
    get_l2_pending_count,
    mark_l2_failed,
    upsert_semantic_cache,
)


def test_upsert_semantic_cache_inserts_and_replaces(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        upsert_semantic_cache(
            conn, content_hash="a" * 64,
            summary="Validates user credentials.",
            role_tags=["auth", "validator"],
            side_effects=["db_read"],
            confidence=0.82,
            generated_at=1000,
            generator_model="ollama:qwen2.5:7b",
        )
        row = conn.execute(
            "SELECT * FROM semantic_cache WHERE content_hash=?", ("a" * 64,)
        ).fetchone()
        assert row["summary"] == "Validates user credentials."
        assert json.loads(row["role_tags"]) == ["auth", "validator"]
        assert row["confidence"] == 0.82

        # Re-upsert should replace.
        upsert_semantic_cache(
            conn, content_hash="a" * 64,
            summary="A different summary.",
            role_tags=["validator"],
            side_effects=[],
            confidence=0.5,
            generated_at=2000,
            generator_model="ollama:qwen2.5:7b",
        )
        row = conn.execute(
            "SELECT * FROM semantic_cache WHERE content_hash=?", ("a" * 64,)
        ).fetchone()
        assert row["summary"] == "A different summary."
        assert row["confidence"] == 0.5
    finally:
        conn.close()


def test_enqueue_l2_adds_row(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="b" * 64, enqueued_at=100)
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()
        assert row["enqueued_at"] == 100
        assert row["attempts"] == 0
    finally:
        conn.close()


def test_enqueue_l2_idempotent(tmp_db_path: Path):
    """Re-enqueueing the same hash is a no-op (don't reset attempts)."""
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=100)
        # Simulate a failed attempt incrementing attempts
        conn.execute(
            "UPDATE l2_queue SET attempts=2 WHERE content_hash=?", ("c" * 64,)
        )
        conn.commit()
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=200)
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("c" * 64,)
        ).fetchone()
        # attempts preserved; enqueued_at unchanged.
        assert row["attempts"] == 2
        assert row["enqueued_at"] == 100
    finally:
        conn.close()


def test_dequeue_l2_returns_oldest_lowest_attempts(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="a" * 64, enqueued_at=100)
        enqueue_l2(conn, content_hash="b" * 64, enqueued_at=50)
        enqueue_l2(conn, content_hash="c" * 64, enqueued_at=200)
        # Mark "a" as failed once; should sort after fresh entries.
        conn.execute(
            "UPDATE l2_queue SET attempts=1 WHERE content_hash=?", ("a" * 64,)
        )
        conn.commit()
        first = dequeue_l2(conn)
        assert first == "b" * 64  # lowest attempts (0) + earliest enqueued_at
    finally:
        conn.close()


def test_dequeue_l2_empty_returns_none(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        assert dequeue_l2(conn) is None
    finally:
        conn.close()


def test_mark_l2_failed_increments_attempts_and_records_error(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="d" * 64, enqueued_at=100)
        mark_l2_failed(conn, content_hash="d" * 64, error="connection refused")
        row = conn.execute(
            "SELECT * FROM l2_queue WHERE content_hash=?", ("d" * 64,)
        ).fetchone()
        assert row["attempts"] == 1
        assert row["last_error"] == "connection refused"
    finally:
        conn.close()


def test_dequeue_l2_drops_after_too_many_attempts(tmp_db_path: Path):
    """After 5 failed attempts a row should be skipped (treated as poisoned)."""
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="e" * 64, enqueued_at=100)
        for _ in range(5):
            mark_l2_failed(conn, content_hash="e" * 64, error="boom")
        # Still enqueued, but dequeue should not return it (attempts >= MAX_ATTEMPTS)
        from repolens.store.writes import L2_MAX_ATTEMPTS
        assert L2_MAX_ATTEMPTS == 5
        assert dequeue_l2(conn) is None
    finally:
        conn.close()


def test_get_l2_pending_count(tmp_db_path: Path):
    conn = open_store(tmp_db_path)
    try:
        enqueue_l2(conn, content_hash="x" * 64, enqueued_at=1)
        enqueue_l2(conn, content_hash="y" * 64, enqueued_at=2)
        # One poisoned entry shouldn't count toward pending.
        enqueue_l2(conn, content_hash="z" * 64, enqueued_at=3)
        for _ in range(5):
            mark_l2_failed(conn, content_hash="z" * 64, error="boom")
        assert get_l2_pending_count(conn) == 2
    finally:
        conn.close()
```

- [ ] **Step 3.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v
```

Expected: 8 import errors / failures.

- [ ] **Step 3.3: Append helpers to `src/repolens/store/writes.py`**

Append to the END of the file:

```python
import json

L2_MAX_ATTEMPTS: int = 5


def upsert_semantic_cache(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
    summary: str,
    role_tags: list[str],
    side_effects: list[str] | None,
    confidence: float,
    generated_at: int,
    generator_model: str,
) -> None:
    conn.execute(
        """
        INSERT INTO semantic_cache (
            content_hash, summary, role_tags, side_effects,
            confidence, generated_at, generator_model
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(content_hash) DO UPDATE SET
            summary = excluded.summary,
            role_tags = excluded.role_tags,
            side_effects = excluded.side_effects,
            confidence = excluded.confidence,
            generated_at = excluded.generated_at,
            generator_model = excluded.generator_model
        """,
        (
            content_hash, summary,
            json.dumps(list(role_tags)),
            json.dumps(list(side_effects)) if side_effects is not None else None,
            float(confidence), int(generated_at), generator_model,
        ),
    )


def enqueue_l2(conn: sqlite3.Connection, *, content_hash: str, enqueued_at: int) -> None:
    """Add `content_hash` to the work queue. No-op if already queued
    (preserves attempts + enqueued_at)."""
    conn.execute(
        "INSERT OR IGNORE INTO l2_queue (content_hash, enqueued_at) VALUES (?, ?)",
        (content_hash, int(enqueued_at)),
    )


def dequeue_l2(conn: sqlite3.Connection) -> str | None:
    """Return the next content_hash to process (lowest attempts, then oldest).

    Skips entries whose `attempts` has reached L2_MAX_ATTEMPTS — those are
    considered poisoned. Does NOT delete the row; the caller must call
    `mark_l2_done` (delete) or `mark_l2_failed` (increment).
    """
    row = conn.execute(
        """
        SELECT content_hash FROM l2_queue
        WHERE attempts < ?
        ORDER BY attempts ASC, enqueued_at ASC
        LIMIT 1
        """,
        (L2_MAX_ATTEMPTS,),
    ).fetchone()
    return row["content_hash"] if row else None


def mark_l2_failed(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
    error: str,
) -> None:
    conn.execute(
        "UPDATE l2_queue SET attempts = attempts + 1, last_error = ? "
        "WHERE content_hash = ?",
        (error, content_hash),
    )


def mark_l2_done(conn: sqlite3.Connection, *, content_hash: str) -> None:
    """Remove a successfully-generated entry from the queue."""
    conn.execute("DELETE FROM l2_queue WHERE content_hash = ?", (content_hash,))


def get_l2_pending_count(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM l2_queue WHERE attempts < ?",
        (L2_MAX_ATTEMPTS,),
    ).fetchone()
    return int(row["n"])
```

(Note: also adds `mark_l2_done` even though it's not directly tested here — the worker will use it. Keep this commit self-contained.)

- [ ] **Step 3.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/store/test_writes.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/store tests/store
```

Expected: all green.

- [ ] **Step 3.5: Commit**

```bash
git add src/repolens/store/writes.py tests/store/test_writes.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(store): semantic_cache + l2_queue write helpers"
```

---

## Task 4: Ollama HTTP client

**Files:**
- Create: `src/repolens/semantic/__init__.py` (empty)
- Create: `src/repolens/semantic/ollama.py`
- Create: `tests/semantic/__init__.py` (empty)
- Create: `tests/semantic/test_ollama.py`

Thin wrapper over Ollama's `/api/generate` endpoint. Uses `httpx` (already a transitive dep of `mcp`). Designed for dependency injection: `OllamaClient(base_url, model, transport=...)` so tests can pass a mock transport.

- [ ] **Step 4.1: Create empty package files**

```bash
.venv/Scripts/python.exe -c "
from pathlib import Path
Path('src/repolens/semantic').mkdir(parents=True, exist_ok=True)
Path('tests/semantic').mkdir(parents=True, exist_ok=True)
Path('src/repolens/semantic/__init__.py').touch()
Path('tests/semantic/__init__.py').touch()
"
```

- [ ] **Step 4.2: Write the failing test**

Create `tests/semantic/test_ollama.py`:

```python
import json

import httpx
import pytest

from repolens.semantic.ollama import OllamaClient, OllamaError


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_generate_returns_response_text():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/generate"
        body = json.loads(req.content)
        assert body["model"] == "qwen2.5:7b"
        assert body["prompt"].startswith("Summarize")
        assert body["format"] == "json"
        assert body["stream"] is False
        return httpx.Response(200, json={"response": '{"summary": "ok"}'})

    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    out = client.generate_json("Summarize: foo()")
    assert out == '{"summary": "ok"}'


def test_generate_raises_on_http_error():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "broken"})

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    with pytest.raises(OllamaError):
        client.generate_json("anything")


def test_generate_raises_on_connection_error():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    with pytest.raises(OllamaError):
        client.generate_json("anything")


def test_is_available_true_when_model_present():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/tags"
        return httpx.Response(200, json={
            "models": [{"name": "qwen2.5:7b"}, {"name": "llama3:8b"}],
        })

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is True


def test_is_available_false_when_unreachable():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nope")

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is False


def test_is_available_false_when_model_missing():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "llama3:8b"}]})

    client = OllamaClient(
        base_url="http://localhost:11434", model="qwen2.5:7b",
        transport=_mock_transport(handler),
    )
    assert client.is_available() is False
```

- [ ] **Step 4.3: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_ollama.py -v
```

Expected: 6 errors / `ModuleNotFoundError`.

- [ ] **Step 4.4: Implement**

Create `src/repolens/semantic/ollama.py`:

```python
"""Thin Ollama HTTP client.

Designed for dependency injection: pass `transport=httpx.MockTransport(...)`
in tests so we never need a live Ollama. Production code uses the default
transport which talks to the real local instance.
"""
from __future__ import annotations

import httpx


class OllamaError(RuntimeError):
    """Any failure talking to Ollama (HTTP error, connection error, bad JSON)."""


class OllamaClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = httpx.Client(
            base_url=self._base_url,
            transport=transport,
            timeout=timeout_seconds,
        )

    def generate_json(self, prompt: str) -> str:
        """Call /api/generate with format=json. Returns the model's `response` string."""
        try:
            r = self._client.post(
                "/api/generate",
                json={
                    "model": self._model,
                    "prompt": prompt,
                    "format": "json",
                    "stream": False,
                },
            )
        except httpx.HTTPError as e:
            raise OllamaError(f"http error: {e}") from e
        if r.status_code >= 400:
            raise OllamaError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            payload = r.json()
        except Exception as e:  # noqa: BLE001
            raise OllamaError(f"non-json response: {e}") from e
        response = payload.get("response")
        if not isinstance(response, str):
            raise OllamaError(f"missing 'response' field in {payload!r}")
        return response

    def is_available(self) -> bool:
        """Return True if Ollama is reachable AND has the configured model loaded."""
        try:
            r = self._client.get("/api/tags")
        except httpx.HTTPError:
            return False
        if r.status_code != 200:
            return False
        try:
            models = r.json().get("models") or []
        except Exception:  # noqa: BLE001
            return False
        names = {m.get("name") for m in models if isinstance(m, dict)}
        return self._model in names

    def close(self) -> None:
        self._client.close()
```

- [ ] **Step 4.5: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_ollama.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/semantic tests/semantic
```

Expected: 6 passed; ruff clean.

- [ ] **Step 4.6: Commit**

```bash
git add src/repolens/semantic/__init__.py src/repolens/semantic/ollama.py tests/semantic/__init__.py tests/semantic/test_ollama.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(semantic): Ollama HTTP client with transport injection for tests"
```

---

## Task 5: Prompt template + structured response parser

**Files:**
- Create: `src/repolens/semantic/prompt.py`
- Create: `tests/semantic/test_prompt.py`

Three concerns:
1. Build a prompt that asks the LLM for `{summary, role_tags, side_effects, confidence}` constrained to the closed enum.
2. Parse the LLM's JSON response.
3. Validate role_tags / side_effects are subsets of the closed enums; clamp confidence to [0, 1].

- [ ] **Step 5.1: Write the failing test**

Create `tests/semantic/test_prompt.py`:

```python
import json

import pytest

from repolens.semantic.prompt import (
    L2Generation,
    PromptInputs,
    build_prompt,
    parse_response,
)


def test_build_prompt_includes_signature_and_role_tags_enum():
    prompt = build_prompt(PromptInputs(
        qualified_name="pkg.auth.authenticate",
        kind="function",
        signature="def authenticate(name: str, pw: str) -> bool",
        body_text="def authenticate(name, pw):\n    return User(name).check(pw)",
        file_path="pkg/auth.py",
    ))
    assert "pkg.auth.authenticate" in prompt
    assert "auth" in prompt   # role_tags enum should be listed
    assert "db_read" in prompt  # side_effects enum should be listed
    assert "JSON" in prompt or "json" in prompt


def test_parse_response_round_trips_valid_json():
    raw = json.dumps({
        "summary": "Authenticates a user against the auth backend.",
        "role_tags": ["auth", "validator"],
        "side_effects": ["db_read"],
        "confidence": 0.9,
    })
    parsed = parse_response(raw)
    assert isinstance(parsed, L2Generation)
    assert parsed.summary == "Authenticates a user against the auth backend."
    assert parsed.role_tags == ["auth", "validator"]
    assert parsed.confidence == 0.9


def test_parse_response_drops_unknown_role_tags():
    raw = json.dumps({
        "summary": "x",
        "role_tags": ["auth", "made_up_tag", "validator"],
        "side_effects": [],
        "confidence": 0.5,
    })
    parsed = parse_response(raw)
    assert "made_up_tag" not in parsed.role_tags
    assert "auth" in parsed.role_tags


def test_parse_response_clamps_confidence():
    raw = json.dumps({
        "summary": "x", "role_tags": [], "side_effects": [],
        "confidence": 1.7,
    })
    parsed = parse_response(raw)
    assert 0.0 <= parsed.confidence <= 1.0


def test_parse_response_raises_on_missing_summary():
    raw = json.dumps({"role_tags": [], "confidence": 0.5})
    with pytest.raises(ValueError):
        parse_response(raw)


def test_parse_response_raises_on_invalid_json():
    with pytest.raises(ValueError):
        parse_response("this is not json")
```

- [ ] **Step 5.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_prompt.py -v
```

Expected: 6 errors / `ModuleNotFoundError`.

- [ ] **Step 5.3: Implement**

Create `src/repolens/semantic/prompt.py`:

```python
"""LLM prompt builder + structured response parser for L2 cache entries."""
from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import BaseModel

from repolens.constants import ROLE_TAGS, SIDE_EFFECTS

_PROMPT_TEMPLATE = """\
Summarize this code symbol in JSON. Use ONLY the closed-enum values listed below
for `role_tags` and `side_effects`. If nothing fits, return an empty array — do
not invent new tags.

ROLE_TAGS (pick 0-3 that best describe the symbol's role):
{role_tags_list}

SIDE_EFFECTS (pick 0-3 that describe what the symbol touches):
{side_effects_list}

Symbol: {qualified_name}
Kind: {kind}
File: {file_path}
Signature: {signature}
Body:
{body_text}

Respond with ONLY a JSON object, no prose, with this exact shape:
{{
  "summary": "<one sentence, ~20 words, what this symbol does>",
  "role_tags": ["..."],
  "side_effects": ["..."],
  "confidence": <float 0..1, your confidence in this summary>
}}
"""


@dataclass(frozen=True)
class PromptInputs:
    qualified_name: str
    kind: str
    signature: str | None
    body_text: str | None
    file_path: str


class L2Generation(BaseModel):
    summary: str
    role_tags: list[str]
    side_effects: list[str]
    confidence: float


def build_prompt(inputs: PromptInputs) -> str:
    """Render the prompt for the LLM."""
    role_list = "\n".join(f"  - {t}" for t in sorted(ROLE_TAGS))
    se_list = "\n".join(f"  - {t}" for t in sorted(SIDE_EFFECTS))
    return _PROMPT_TEMPLATE.format(
        role_tags_list=role_list,
        side_effects_list=se_list,
        qualified_name=inputs.qualified_name,
        kind=inputs.kind,
        file_path=inputs.file_path,
        signature=inputs.signature or "(no signature)",
        body_text=(inputs.body_text or "(body not available)")[:4000],
    )


def parse_response(raw: str) -> L2Generation:
    """Parse the LLM's JSON response, dropping unknown tags and clamping confidence.

    Raises ValueError on malformed JSON or missing required `summary`.
    """
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"non-json response: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object, got {type(data).__name__}")
    if "summary" not in data or not isinstance(data["summary"], str):
        raise ValueError("missing or non-string `summary`")

    role_tags_in = data.get("role_tags") or []
    if not isinstance(role_tags_in, list):
        role_tags_in = []
    role_tags = [t for t in role_tags_in if isinstance(t, str) and t in ROLE_TAGS]

    side_effects_in = data.get("side_effects") or []
    if not isinstance(side_effects_in, list):
        side_effects_in = []
    side_effects = [t for t in side_effects_in if isinstance(t, str) and t in SIDE_EFFECTS]

    confidence_raw = data.get("confidence", 0.5)
    try:
        confidence = max(0.0, min(1.0, float(confidence_raw)))
    except (TypeError, ValueError):
        confidence = 0.5

    return L2Generation(
        summary=data["summary"].strip(),
        role_tags=role_tags,
        side_effects=side_effects,
        confidence=confidence,
    )
```

- [ ] **Step 5.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_prompt.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/semantic tests/semantic
```

Expected: 6 passed; ruff clean.

- [ ] **Step 5.5: Commit**

```bash
git add src/repolens/semantic/prompt.py tests/semantic/test_prompt.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(semantic): prompt builder + closed-enum response validator"
```

---

## Task 6: L2 generator — orchestrate prompt → LLM → cache write

**Files:**
- Create: `src/repolens/semantic/generator.py`
- Create: `tests/semantic/test_generator.py`

`generate_for_symbol(conn, ollama_client, content_hash) -> bool`:
1. Look up the symbol's metadata + body text by content_hash.
2. Build the prompt.
3. Call Ollama; on error, raise (caller marks failed).
4. Parse the response.
5. Upsert the result into `semantic_cache`.
6. Mark the queue entry done.
7. Return True on success; raise OllamaError or ValueError otherwise.

- [ ] **Step 6.1: Write the failing test**

Create `tests/semantic/test_generator.py`:

```python
import json
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from repolens.indexer.orchestrator import full_reindex
from repolens.semantic.generator import generate_for_symbol
from repolens.semantic.ollama import OllamaError
from repolens.store.connection import open_store
from repolens.store.writes import enqueue_l2
from repolens.util.git import head_commit_hash


def _make_indexed_repo(git_python_repo) -> Path:
    repo = git_python_repo()
    full_reindex(
        repo_root=repo,
        db_path=repo / ".repolens" / "index.db",
        commit_hash=head_commit_hash(repo),
    )
    return repo


def test_generate_for_symbol_writes_cache(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"
    conn = open_store(db)
    try:
        # Pick any indexed symbol's content_hash.
        row = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()
        ch = row["content_hash"]
        enqueue_l2(conn, content_hash=ch, enqueued_at=int(time.time()))
        conn.commit()

        client = MagicMock()
        client.generate_json.return_value = json.dumps({
            "summary": "Authenticates a user.",
            "role_tags": ["auth"],
            "side_effects": ["db_read"],
            "confidence": 0.9,
        })
        client._model = "qwen2.5:7b"

        ok = generate_for_symbol(conn, client, content_hash=ch, repo_root=repo)
        assert ok is True

        cached = conn.execute(
            "SELECT summary, confidence FROM semantic_cache WHERE content_hash=?",
            (ch,),
        ).fetchone()
        assert cached["summary"] == "Authenticates a user."
        assert cached["confidence"] == 0.9

        # Queue entry removed.
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", (ch,)
        ).fetchone()[0]
        assert n == 0
    finally:
        conn.close()


def test_generate_for_symbol_unknown_hash_returns_false(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        ok = generate_for_symbol(
            conn, MagicMock(), content_hash="z" * 64, repo_root=repo,
        )
        assert ok is False
    finally:
        conn.close()


def test_generate_for_symbol_propagates_ollama_error(git_python_repo):
    repo = _make_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"
    conn = open_store(db)
    try:
        row = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()
        ch = row["content_hash"]
        client = MagicMock()
        client.generate_json.side_effect = OllamaError("boom")
        client._model = "qwen2.5:7b"

        with pytest.raises(OllamaError):
            generate_for_symbol(conn, client, content_hash=ch, repo_root=repo)
    finally:
        conn.close()
```

- [ ] **Step 6.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_generator.py -v
```

Expected: 3 errors / `ModuleNotFoundError`.

- [ ] **Step 6.3: Implement**

Create `src/repolens/semantic/generator.py`:

```python
"""Generate an L2 cache entry for a single symbol."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from repolens.semantic.ollama import OllamaClient
from repolens.semantic.prompt import PromptInputs, build_prompt, parse_response
from repolens.store.writes import mark_l2_done, upsert_semantic_cache


def generate_for_symbol(
    conn: sqlite3.Connection,
    client: OllamaClient,
    *,
    content_hash: str,
    repo_root: Path,
) -> bool:
    """Generate an L2 entry for the symbol identified by `content_hash`.

    Returns False if the content_hash isn't in the symbols table (already
    deleted or never indexed). Raises OllamaError on transport failure or
    ValueError on malformed LLM output — caller should `mark_l2_failed`.
    """
    row = conn.execute(
        """
        SELECT s.qualified_name, s.kind, s.signature,
               s.byte_start, s.byte_end, f.path AS path
        FROM symbols s
        JOIN files f ON f.id = s.file_id
        WHERE s.content_hash = ?
        LIMIT 1
        """,
        (content_hash,),
    ).fetchone()
    if row is None:
        return False

    body_text: str | None = None
    abs_path = repo_root / row["path"]
    if abs_path.exists():
        try:
            file_bytes = abs_path.read_bytes()
            slice_bytes = file_bytes[row["byte_start"]: row["byte_end"]]
            body_text = slice_bytes.decode("utf-8", errors="replace")
        except OSError:
            body_text = None

    prompt = build_prompt(PromptInputs(
        qualified_name=row["qualified_name"],
        kind=row["kind"],
        signature=row["signature"],
        body_text=body_text,
        file_path=row["path"],
    ))
    raw = client.generate_json(prompt)
    parsed = parse_response(raw)

    upsert_semantic_cache(
        conn,
        content_hash=content_hash,
        summary=parsed.summary,
        role_tags=parsed.role_tags,
        side_effects=parsed.side_effects,
        confidence=parsed.confidence,
        generated_at=int(time.time()),
        generator_model=f"ollama:{getattr(client, '_model', 'unknown')}",
    )
    # Refresh FTS so conceptual-via-L2 sees the new summary.
    conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
    mark_l2_done(conn, content_hash=content_hash)
    conn.commit()
    return True
```

- [ ] **Step 6.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_generator.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/semantic tests/semantic
```

Expected: 3 passed; ruff clean.

- [ ] **Step 6.5: Commit**

```bash
git add src/repolens/semantic/generator.py tests/semantic/test_generator.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(semantic): generate_for_symbol orchestrator (prompt → ollama → cache)"
```

---

## Task 7: L2 lookup API + lazy enqueue helper

**Files:**
- Create: `src/repolens/semantic/cache.py`
- Create: `tests/semantic/test_cache.py`

Two read functions and one write helper:
- `get_cached(conn, content_hash) -> dict | None` — return cached L2 entry or None
- `lookup_or_enqueue(conn, content_hash) -> dict | None` — return cached entry; on miss, enqueue + return None
- `lookup_many_or_enqueue(conn, content_hashes) -> dict[content_hash, dict]` — batch version (only returns cached entries; missing ones are enqueued)

- [ ] **Step 7.1: Write the failing test**

Create `tests/semantic/test_cache.py`:

```python
import json
import time

from repolens.semantic.cache import (
    get_cached,
    lookup_many_or_enqueue,
    lookup_or_enqueue,
)
from repolens.store.connection import open_store
from repolens.store.writes import upsert_semantic_cache


def _seed(conn, ch="a" * 64):
    upsert_semantic_cache(
        conn, content_hash=ch,
        summary="Does a thing.",
        role_tags=["auth"],
        side_effects=["db_read"],
        confidence=0.7,
        generated_at=1000,
        generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()


def test_get_cached_returns_dict(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn)
        entry = get_cached(conn, content_hash="a" * 64)
        assert entry is not None
        assert entry["summary"] == "Does a thing."
        assert entry["role_tags"] == ["auth"]
        assert entry["confidence"] == 0.7
    finally:
        conn.close()


def test_get_cached_unknown_returns_none(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        assert get_cached(conn, content_hash="z" * 64) is None
    finally:
        conn.close()


def test_lookup_or_enqueue_hit_does_not_enqueue(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn)
        entry = lookup_or_enqueue(conn, content_hash="a" * 64)
        assert entry is not None
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("a" * 64,)
        ).fetchone()[0]
        assert n == 0
    finally:
        conn.close()


def test_lookup_or_enqueue_miss_enqueues_and_returns_none(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        entry = lookup_or_enqueue(conn, content_hash="b" * 64)
        assert entry is None
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()


def test_lookup_many_or_enqueue_mixed(tmp_db_path):
    conn = open_store(tmp_db_path)
    try:
        _seed(conn, ch="a" * 64)
        results = lookup_many_or_enqueue(conn, content_hashes=["a" * 64, "b" * 64])
        assert "a" * 64 in results and results["a" * 64]["summary"] == "Does a thing."
        assert "b" * 64 not in results
        # The miss got enqueued.
        n = conn.execute(
            "SELECT COUNT(*) FROM l2_queue WHERE content_hash=?", ("b" * 64,)
        ).fetchone()[0]
        assert n == 1
    finally:
        conn.close()
```

- [ ] **Step 7.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_cache.py -v
```

Expected: 5 errors / `ModuleNotFoundError`.

- [ ] **Step 7.3: Implement**

Create `src/repolens/semantic/cache.py`:

```python
"""L2 cache read API + lazy enqueue helper."""
from __future__ import annotations

import json
import sqlite3
import time

from repolens.store.writes import enqueue_l2


def _row_to_entry(row) -> dict:
    return {
        "summary": row["summary"],
        "role_tags": json.loads(row["role_tags"]) if row["role_tags"] else [],
        "side_effects": json.loads(row["side_effects"]) if row["side_effects"] else [],
        "confidence": float(row["confidence"]),
        "generated_at": int(row["generated_at"]),
        "generator_model": row["generator_model"],
    }


def get_cached(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
) -> dict | None:
    row = conn.execute(
        "SELECT * FROM semantic_cache WHERE content_hash = ?",
        (content_hash,),
    ).fetchone()
    return _row_to_entry(row) if row else None


def lookup_or_enqueue(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
) -> dict | None:
    """Return cached entry or None. On None, enqueue for the worker."""
    entry = get_cached(conn, content_hash=content_hash)
    if entry is not None:
        return entry
    enqueue_l2(conn, content_hash=content_hash, enqueued_at=int(time.time()))
    conn.commit()
    return None


def lookup_many_or_enqueue(
    conn: sqlite3.Connection,
    *,
    content_hashes: list[str],
) -> dict[str, dict]:
    """Return {content_hash → entry} for cache hits. Misses are enqueued.

    Bulk-enqueueing avoids the per-row commit overhead of looping
    `lookup_or_enqueue`.
    """
    if not content_hashes:
        return {}
    placeholders = ",".join("?" * len(content_hashes))
    rows = conn.execute(
        f"SELECT * FROM semantic_cache WHERE content_hash IN ({placeholders})",
        content_hashes,
    ).fetchall()
    found = {r["content_hash"]: _row_to_entry(r) for r in rows}

    missing = [ch for ch in content_hashes if ch not in found]
    now = int(time.time())
    for ch in missing:
        enqueue_l2(conn, content_hash=ch, enqueued_at=now)
    if missing:
        conn.commit()
    return found
```

- [ ] **Step 7.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_cache.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/semantic tests/semantic
```

Expected: 5 passed; ruff clean.

- [ ] **Step 7.5: Commit**

```bash
git add src/repolens/semantic/cache.py tests/semantic/test_cache.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(semantic): L2 cache lookup + lazy enqueue helpers"
```

---

## Task 8: Background worker thread

**Files:**
- Create: `src/repolens/semantic/worker.py`
- Create: `tests/semantic/test_worker.py`

A daemon thread that drains the queue. Each iteration:
1. Open its own SQLite connection (sqlite3 connections aren't cross-thread safe by default).
2. Dequeue one content_hash.
3. Call `generate_for_symbol`. On success: queue entry already deleted by generator. On failure: `mark_l2_failed`.
4. Sleep briefly between iterations to yield CPU.
5. Honor a `stop_event` for graceful shutdown.

- [ ] **Step 8.1: Write the failing test**

Create `tests/semantic/test_worker.py`:

```python
import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

from repolens.indexer.orchestrator import full_reindex
from repolens.semantic.worker import L2Worker
from repolens.store.connection import open_store
from repolens.store.writes import enqueue_l2
from repolens.util.git import head_commit_hash


def _seed_indexed_repo(git_python_repo) -> tuple[Path, str]:
    repo = git_python_repo()
    full_reindex(
        repo_root=repo,
        db_path=repo / ".repolens" / "index.db",
        commit_hash=head_commit_hash(repo),
    )
    conn = open_store(repo / ".repolens" / "index.db")
    try:
        ch = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()["content_hash"]
        enqueue_l2(conn, content_hash=ch, enqueued_at=int(time.time()))
        conn.commit()
    finally:
        conn.close()
    return repo, ch


def test_worker_drains_one_pending_entry(git_python_repo):
    repo, ch = _seed_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"

    client = MagicMock()
    client.generate_json.return_value = json.dumps({
        "summary": "X.", "role_tags": ["auth"], "side_effects": [], "confidence": 0.5,
    })
    client._model = "qwen2.5:7b"

    stop = threading.Event()
    worker = L2Worker(
        db_path=db, repo_root=repo, ollama_client=client,
        stop_event=stop, idle_sleep_seconds=0.05,
    )
    worker.start()
    # Wait for the cache to be populated, up to 5 seconds.
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        conn = open_store(db)
        try:
            row = conn.execute(
                "SELECT 1 FROM semantic_cache WHERE content_hash=?", (ch,)
            ).fetchone()
        finally:
            conn.close()
        if row:
            break
        time.sleep(0.1)
    stop.set()
    worker.join(timeout=2.0)

    assert row is not None, "worker did not populate the cache in time"


def test_worker_marks_failure_on_ollama_error(git_python_repo):
    from repolens.semantic.ollama import OllamaError

    repo, ch = _seed_indexed_repo(git_python_repo)
    db = repo / ".repolens" / "index.db"

    client = MagicMock()
    client.generate_json.side_effect = OllamaError("boom")
    client._model = "qwen2.5:7b"

    stop = threading.Event()
    worker = L2Worker(
        db_path=db, repo_root=repo, ollama_client=client,
        stop_event=stop, idle_sleep_seconds=0.05,
    )
    worker.start()
    # Wait until attempts > 0 (worker tried at least once).
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        conn = open_store(db)
        try:
            row = conn.execute(
                "SELECT attempts FROM l2_queue WHERE content_hash=?", (ch,)
            ).fetchone()
        finally:
            conn.close()
        if row and row["attempts"] > 0:
            break
        time.sleep(0.1)
    stop.set()
    worker.join(timeout=2.0)

    assert row is not None and row["attempts"] >= 1
```

- [ ] **Step 8.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_worker.py -v
```

Expected: 2 errors / `ModuleNotFoundError`.

- [ ] **Step 8.3: Implement**

Create `src/repolens/semantic/worker.py`:

```python
"""Background daemon thread that drains the L2 queue."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from repolens.semantic.generator import generate_for_symbol
from repolens.semantic.ollama import OllamaClient, OllamaError
from repolens.store.connection import open_store
from repolens.store.writes import dequeue_l2, mark_l2_failed

_log = logging.getLogger(__name__)


class L2Worker(threading.Thread):
    """Drains the l2_queue table, generating one cache entry per iteration.

    Runs as a daemon thread so process exit terminates it. Use `stop_event` to
    signal a graceful shutdown.
    """

    def __init__(
        self,
        *,
        db_path: Path,
        repo_root: Path,
        ollama_client: OllamaClient,
        stop_event: threading.Event,
        idle_sleep_seconds: float = 0.5,
    ) -> None:
        super().__init__(daemon=True, name="repolens-l2-worker")
        self._db_path = db_path
        self._repo_root = repo_root
        self._client = ollama_client
        self._stop = stop_event
        self._idle_sleep = idle_sleep_seconds

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as e:  # noqa: BLE001
                _log.exception("L2 worker iteration crashed: %s", e)
            self._stop.wait(timeout=self._idle_sleep)

    def _tick(self) -> None:
        conn = open_store(self._db_path)
        try:
            content_hash = dequeue_l2(conn)
            if content_hash is None:
                return
            try:
                generate_for_symbol(
                    conn, self._client,
                    content_hash=content_hash, repo_root=self._repo_root,
                )
            except OllamaError as e:
                mark_l2_failed(conn, content_hash=content_hash, error=str(e)[:500])
                conn.commit()
            except ValueError as e:
                # Bad LLM output — don't infinite-retry; bump attempts.
                mark_l2_failed(conn, content_hash=content_hash, error=str(e)[:500])
                conn.commit()
        finally:
            conn.close()
```

- [ ] **Step 8.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/semantic/test_worker.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/semantic tests/semantic
```

Expected: 2 passed; ruff clean.

- [ ] **Step 8.5: Commit**

```bash
git add src/repolens/semantic/worker.py tests/semantic/test_worker.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(semantic): L2Worker daemon thread drains the queue"
```

---

## Task 9: Update `drill` for level=2

**Files:**
- Modify: `src/repolens/server/tools/drill.py`
- Modify: `tests/server/test_drill.py`

When `level=2`, look up L2 by content_hash. On hit, return `summary`. On miss, enqueue and return `summary=None` (Plan-03 behavior).

- [ ] **Step 9.1: Update test**

In `tests/server/test_drill.py`, **DELETE** the entire `test_drill_level_2_summary_is_none_until_plan_04` function and **ADD** these two new test functions in the same place:

```python
def test_drill_level_2_returns_cached_summary(indexed_repo):
    """When L2 is populated, level=2 returns the summary."""
    from repolens.store.writes import upsert_semantic_cache
    repo, conn = indexed_repo

    # Seed L2 directly for the authenticate symbol.
    row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=row["content_hash"],
        summary="Authenticates a user against the backend.",
        role_tags=["auth"], side_effects=["db_read"],
        confidence=0.9, generated_at=1000, generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()

    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=2)
    assert detail is not None
    assert detail.summary == "Authenticates a user against the backend."


def test_drill_level_2_missing_l2_enqueues_and_returns_none(indexed_repo):
    """L2 cache miss enqueues for the worker and returns summary=None."""
    repo, conn = indexed_repo
    detail = drill(conn, repo_root=repo, qualified_name="pkg.auth.authenticate", level=2)
    assert detail is not None
    assert detail.summary is None
    # Queue entry created for this symbol's content_hash.
    n = conn.execute("SELECT COUNT(*) FROM l2_queue").fetchone()[0]
    assert n >= 1
```

- [ ] **Step 9.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_drill.py -v
```

Expected: 2 failures from the new tests (drill doesn't lookup L2 yet). If the old `test_drill_level_2_summary_is_none_until_plan_04` function is still in the file, delete it now — leaving it makes the suite fail differently. After deletion + adding the new tests, the failing-test count for this file should be 2.

- [ ] **Step 9.3: Update `src/repolens/server/tools/drill.py`**

Replace the entire file with:

```python
"""`drill` — expand a symbol at level 1 (metadata), 2 (L2 summary), or 3 (source)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from repolens.semantic.cache import lookup_or_enqueue
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolDetail


def drill(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    qualified_name: str,
    level: Literal[1, 2, 3],
) -> SymbolDetail | None:
    """Return the symbol's metadata, L2 summary (if cached), and/or raw source."""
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

    if level >= 2:
        cached = lookup_or_enqueue(conn, content_hash=row["content_hash"])
        if cached is not None:
            summary = cached["summary"]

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

- [ ] **Step 9.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_drill.py -v
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: all green.

- [ ] **Step 9.5: Commit**

```bash
git add src/repolens/server/tools/drill.py tests/server/test_drill.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server/drill): level=2 returns L2 summary (cache miss enqueues)"
```

---

## Task 10: Update `compositional` and `repo_overview` to use L2

**Files:**
- Modify: `src/repolens/server/tools/compositional.py`
- Modify: `src/repolens/server/tools/repo_overview.py`
- Modify: `tests/server/test_compositional.py`
- Modify: `tests/server/test_repo_overview.py`

`compositional` JOINs through `semantic_cache.role_tags`. `repo_overview` derives `framework_signals` from aggregated role_tags.

- [ ] **Step 10.1: Update tests**

In `tests/server/test_compositional.py`, **DELETE** the function `test_compositional_role_tags_returns_empty_in_plan_03` and **ADD** these two new test functions in its place:

```python
def test_compositional_role_tags_filter_works(indexed_repo):
    """When L2 is populated, role_tags filter matches symbols."""
    from repolens.store.writes import upsert_semantic_cache
    repo, conn = indexed_repo

    # Seed L2 for two symbols, one with auth tag.
    auth_row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    db_row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.db.get'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=auth_row["content_hash"],
        summary="auth fn", role_tags=["auth", "validator"],
        side_effects=["db_read"], confidence=0.9,
        generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    upsert_semantic_cache(
        conn, content_hash=db_row["content_hash"],
        summary="db fn", role_tags=["db_read"],
        side_effects=[], confidence=0.9,
        generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    conn.commit()

    results = compositional(conn, role_tags=["auth"])
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames
    assert "pkg.db.get" not in qnames


def test_compositional_role_tags_empty_when_l2_empty(indexed_repo):
    """No L2 entries → role_tags filter returns []."""
    repo, conn = indexed_repo
    assert compositional(conn, role_tags=["auth"]) == []
```

In `tests/server/test_repo_overview.py`, **DELETE** the function `test_repo_overview_v1_has_no_framework_signals` and **ADD** these two test functions in its place:

```python
def test_repo_overview_framework_signals_derived_from_role_tags(indexed_repo):
    """When L2 has http_handler / route_handler tags, framework signals appear."""
    from repolens.store.writes import upsert_semantic_cache
    repo, conn = indexed_repo
    # Seed three symbols with handler tags.
    rows = conn.execute("SELECT content_hash FROM symbols LIMIT 3").fetchall()
    for r in rows:
        upsert_semantic_cache(
            conn, content_hash=r["content_hash"],
            summary="x", role_tags=["http_handler", "route_handler"],
            side_effects=[], confidence=0.9,
            generated_at=1, generator_model="ollama:qwen2.5:7b",
        )
    conn.commit()
    ov = repo_overview(conn)
    assert "http_handler" in ov.framework_signals or "route_handler" in ov.framework_signals


def test_repo_overview_framework_signals_empty_when_l2_empty(indexed_repo):
    repo, conn = indexed_repo
    ov = repo_overview(conn)
    assert ov.framework_signals == []
```

- [ ] **Step 10.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server -v
```

Expected: ~4 new/updated failures.

- [ ] **Step 10.3: Update `compositional`**

Replace the body of `compositional` in `src/repolens/server/tools/compositional.py`:

```python
"""`compositional` — JOIN structural + L2 semantic filters."""
from __future__ import annotations

import json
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
    """Filter symbols by structural + semantic criteria.

    - `role_tags`: at least one tag must appear in the symbol's L2 cache entry.
    - `calls_pattern`: SQL LIKE matched against `callee.qualified_name` OR `calls.callee_name`.
    - `in_path`: exact repo-relative file path match.

    Symbols without an L2 entry don't match `role_tags` (they're treated as
    untagged); cache misses are NOT enqueued by this tool — let the AI explicitly
    `drill` to populate.
    """
    sql = [
        "SELECT DISTINCT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
    ]
    where: list[str] = []
    params: list[object] = []

    if role_tags:
        sql.append("JOIN semantic_cache sc ON sc.content_hash = s.content_hash")
        # role_tags is JSON-encoded; use json_each to expand and EXISTS-match any.
        # SQLite supports json_each as a virtual table.
        json_match_clauses = []
        for tag in role_tags:
            json_match_clauses.append(
                "EXISTS (SELECT 1 FROM json_each(sc.role_tags) WHERE value = ?)"
            )
            params.append(tag)
        where.append("(" + " OR ".join(json_match_clauses) + ")")

    if calls_pattern is not None:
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

- [ ] **Step 10.4: Update `repo_overview`**

In `src/repolens/server/tools/repo_overview.py`, replace the implementation. Add a query that aggregates role_tags from `semantic_cache`:

```python
"""`repo_overview` — cold-start structural + semantic summary."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

from repolens.server.types import RepoOverview

# Tags that we consider strong "framework / surface" signals.
_FRAMEWORK_SIGNAL_TAGS: frozenset[str] = frozenset({
    "http_handler", "route_handler", "middleware",
    "cli_command", "scheduler", "worker", "queue_consumer", "queue_producer",
    "migration", "entry_point",
})


def repo_overview(conn: sqlite3.Connection) -> RepoOverview:
    """Return a small structural + semantic overview of the indexed repo."""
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

    # Aggregate framework-signal role_tags across the L2 cache.
    tag_counter: Counter[str] = Counter()
    for r in conn.execute("SELECT role_tags FROM semantic_cache"):
        try:
            tags = json.loads(r["role_tags"]) if r["role_tags"] else []
        except json.JSONDecodeError:
            continue
        for t in tags:
            if t in _FRAMEWORK_SIGNAL_TAGS:
                tag_counter[t] += 1
    # Surface the top 5 framework-relevant tags by frequency.
    framework_signals = [t for t, _ in tag_counter.most_common(5)]

    return RepoOverview(
        head_commit=head_commit,
        languages=languages,
        top_packages=top_packages,
        entry_points=entry_points,
        framework_signals=framework_signals,
    )
```

- [ ] **Step 10.5: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: all green.

- [ ] **Step 10.6: Commit**

```bash
git add src/repolens/server/tools/compositional.py src/repolens/server/tools/repo_overview.py tests/server/test_compositional.py tests/server/test_repo_overview.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server): compositional role_tags filter + repo_overview framework_signals (L2-backed)"
```

---

## Task 11: Update `conceptual` to prefer L2 FTS5

**Files:**
- Modify: `src/repolens/server/tools/conceptual.py`
- Modify: `tests/server/test_conceptual.py`

When L2 has entries, query `semantic_cache_fts` first (richer signal). Fall back to `symbols_fts` for symbols without L2 entries.

- [ ] **Step 11.1: Update test**

Append to `tests/server/test_conceptual.py`:

```python
def test_conceptual_prefers_l2_summary_match(indexed_repo):
    """L2 summary text should outrank L1 name-only matches."""
    from repolens.store.writes import upsert_semantic_cache
    repo, conn = indexed_repo

    # Seed an L2 entry whose summary contains an unusual word that doesn't
    # appear in any symbol name/signature.
    row = conn.execute(
        "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
    ).fetchone()
    upsert_semantic_cache(
        conn, content_hash=row["content_hash"],
        summary="Crepuscular gatekeeper for the application.",
        role_tags=["auth"], side_effects=[],
        confidence=0.9, generated_at=1, generator_model="ollama:qwen2.5:7b",
    )
    conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
    conn.commit()

    results = conceptual(conn, query="crepuscular")
    qnames = {r.qualified_name for r in results}
    assert "pkg.auth.authenticate" in qnames
```

- [ ] **Step 11.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_conceptual.py -v
```

Expected: 1 new failure.

- [ ] **Step 11.3: Implement**

Replace `src/repolens/server/tools/conceptual.py` with:

```python
"""`conceptual` — keyword-fuzzy symbol lookup.

Plan 04: queries L2 (`semantic_cache_fts` over LLM-generated summaries) AND L1
(`symbols_fts` over name/qualified_name/signature). Results are merged; L2 hits
are ranked higher because they reflect actual semantic content.
"""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def _to_fts_query(query: str) -> str:
    """Translate a natural-language query to an FTS5 expression (OR-joined tokens)."""
    tokens = [t for t in query.split() if t]
    if not tokens:
        return ""
    quoted = [f'"{t}"' for t in tokens]
    if len(quoted) == 1:
        return quoted[0]
    return " OR ".join(quoted)


def conceptual(
    conn: sqlite3.Connection,
    *,
    query: str,
    role_tags: list[str] | None = None,
    limit: int = 10,
) -> list[SymbolRef]:
    """Return symbols matching `query`, preferring L2 summary hits over L1."""
    fts_query = _to_fts_query(query)
    if not fts_query:
        return []

    # L2 hits: symbols whose L2 summary matches.
    l2_rows = conn.execute(
        """
        SELECT s.*, f.path AS path, bm25(semantic_cache_fts) AS rank
        FROM semantic_cache_fts
        JOIN semantic_cache sc ON sc.rowid = semantic_cache_fts.rowid
        JOIN symbols s ON s.content_hash = sc.content_hash
        JOIN files f ON f.id = s.file_id
        WHERE semantic_cache_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()

    seen_ids: set[int] = {r["id"] for r in l2_rows}
    results: list[SymbolRef] = [_row_to_symbol_ref(r) for r in l2_rows]

    # Top up from L1 if we still have budget.
    remaining = limit - len(results)
    if remaining > 0:
        l1_rows = conn.execute(
            """
            SELECT s.*, f.path AS path, bm25(symbols_fts) AS rank
            FROM symbols_fts
            JOIN symbols s ON s.id = symbols_fts.rowid
            JOIN files f ON f.id = s.file_id
            WHERE symbols_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (fts_query, remaining + len(seen_ids)),
        ).fetchall()
        for r in l1_rows:
            if r["id"] in seen_ids:
                continue
            results.append(_row_to_symbol_ref(r))
            seen_ids.add(r["id"])
            if len(results) >= limit:
                break

    # If role_tags is specified, filter the merged result by role_tag.
    if role_tags:
        if not results:
            return []
        ids = [r.qualified_name for r in results]
        placeholders = ",".join("?" * len(ids))
        tag_placeholders = ",".join("?" * len(role_tags))
        keep_qnames = {
            r["qualified_name"]
            for r in conn.execute(
                f"""
                SELECT s.qualified_name FROM symbols s
                JOIN semantic_cache sc ON sc.content_hash = s.content_hash
                WHERE s.qualified_name IN ({placeholders})
                  AND EXISTS (
                    SELECT 1 FROM json_each(sc.role_tags)
                    WHERE value IN ({tag_placeholders})
                  )
                """,
                ids + role_tags,
            ).fetchall()
        }
        results = [r for r in results if r.qualified_name in keep_qnames]

    return results[:limit]
```

- [ ] **Step 11.4: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/server/test_conceptual.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/server tests/server
```

Expected: all green.

- [ ] **Step 11.5: Commit**

```bash
git add src/repolens/server/tools/conceptual.py tests/server/test_conceptual.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(server/conceptual): prefer L2 FTS5 over L1 + apply role_tags filter"
```

---

## Task 12: Wire L2 worker into `repolens serve`

**Files:**
- Modify: `src/repolens/server/app.py`
- Modify: `src/repolens/cli/serve.py`

`repolens serve` checks if Ollama is reachable; if yes, starts an `L2Worker` daemon thread alongside the MCP server. If Ollama is unreachable, prints a one-time warning to stderr (NOT stdout — would corrupt the JSON-RPC stream) and runs without L2 generation. The MCP server still works; L2-dependent tools just keep returning null/empty.

- [ ] **Step 12.1: Replace `src/repolens/cli/serve.py` with**:

```python
"""`repolens serve` — start the MCP stdio server (with optional L2 worker)."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import click

from repolens.constants import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL
from repolens.semantic.ollama import OllamaClient
from repolens.semantic.worker import L2Worker
from repolens.server.app import build_server
from repolens.store.connection import SchemaTooNewError, open_store


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--no-l2", is_flag=True, default=False,
                  help="Disable the L2 worker even if Ollama is available.")
    def serve(repo: str, no_l2: bool) -> None:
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

        stop_event = threading.Event()
        worker: L2Worker | None = None
        if not no_l2:
            client = OllamaClient(
                base_url=DEFAULT_OLLAMA_URL, model=DEFAULT_OLLAMA_MODEL,
            )
            if client.is_available():
                worker = L2Worker(
                    db_path=db_path, repo_root=repo_path,
                    ollama_client=client, stop_event=stop_event,
                )
                worker.start()
            else:
                # Stderr only — stdout is the MCP transport.
                print(
                    f"repolens: Ollama not reachable at {DEFAULT_OLLAMA_URL} "
                    f"or model {DEFAULT_OLLAMA_MODEL} not loaded; L2 disabled.",
                    file=sys.stderr,
                )

        server = build_server(conn=conn, repo_root=repo_path)
        try:
            server.run(transport="stdio")
        finally:
            stop_event.set()
            if worker is not None:
                worker.join(timeout=2.0)
            conn.close()
```

- [ ] **Step 12.2: Verify the existing serve smoke tests still pass**

```bash
cd "D:/project_something"
.venv/Scripts/python.exe -m pytest tests/cli/test_serve.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src/repolens/cli
```

Expected: 2 passed (existing tests), full suite green, ruff clean. The smoke tests don't actually start the server long enough to spin up the worker — they only check `--help` and missing-index error.

- [ ] **Step 12.3: Commit**

```bash
git add src/repolens/cli/serve.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(cli/serve): start L2 worker when Ollama available + --no-l2 flag"
```

---

## Task 13: `repolens warm` CLI

**Files:**
- Create: `src/repolens/cli/warm.py`
- Create: `tests/cli/test_warm.py`
- Modify: `src/repolens/cli/main.py`

Eagerly enqueue every public symbol's content_hash. Useful when you want the cache filled in advance rather than lazily on first MCP call.

- [ ] **Step 13.1: Write the failing test**

Create `tests/cli/test_warm.py`:

```python
import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from repolens.cli.main import cli
from repolens.store.connection import open_store


def _make_indexed(tiny_repo_path: Path, work: Path) -> None:
    shutil.copytree(tiny_repo_path, work)
    subprocess.run(["git", "init", "-b", "main"], cwd=work, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=work, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=work, check=True, capture_output=True,
    )
    runner = CliRunner()
    runner.invoke(cli, ["init", "--repo", str(work), "--no-hooks"])


def test_warm_enqueues_all_public_symbols(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "warm"
    _make_indexed(tiny_repo_path, work)

    runner = CliRunner()
    res = runner.invoke(cli, ["warm", "--repo", str(work)])
    assert res.exit_code == 0, res.output
    assert "enqueued" in res.output.lower()

    conn = open_store(work / ".repolens" / "index.db")
    try:
        n = conn.execute("SELECT COUNT(*) FROM l2_queue").fetchone()[0]
        assert n > 0
    finally:
        conn.close()


def test_warm_errors_on_missing_index(tmp_path: Path):
    runner = CliRunner()
    res = runner.invoke(cli, ["warm", "--repo", str(tmp_path)])
    assert res.exit_code != 0
```

- [ ] **Step 13.2: Run + verify failure**

```bash
.venv/Scripts/python.exe -m pytest tests/cli/test_warm.py -v
```

Expected: 2 errors.

- [ ] **Step 13.3: Create `src/repolens/cli/warm.py`**:

```python
"""`repolens warm` — eagerly enqueue every public symbol for L2 generation."""
from __future__ import annotations

import time
from pathlib import Path

import click

from repolens.store.connection import SchemaTooNewError, open_store
from repolens.store.writes import enqueue_l2


def register(group: click.Group) -> None:
    @group.command()
    @click.option("--repo", "repo", type=click.Path(exists=True, file_okay=False),
                  default=".", show_default=True,
                  help="Repository root (default: current directory).")
    @click.option("--include-private", is_flag=True, default=False,
                  help="Also enqueue symbols where is_public=0 (default: public only).")
    def warm(repo: str, include_private: bool) -> None:
        """Enqueue all symbols for L2 generation. Run while `repolens serve` runs."""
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

        try:
            sql = "SELECT DISTINCT content_hash FROM symbols"
            if not include_private:
                sql += " WHERE is_public = 1"
            now = int(time.time())
            count = 0
            with conn:
                for row in conn.execute(sql):
                    enqueue_l2(conn, content_hash=row["content_hash"], enqueued_at=now)
                    count += 1
        finally:
            conn.close()

        click.echo(f"enqueued {count} symbols for L2 generation. "
                   f"Run 'repolens serve' (or it's already running) to drain the queue.")
```

- [ ] **Step 13.4: Wire it into `cli/main.py`**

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
from repolens.cli.serve import register as _register_serve  # noqa: E402
from repolens.cli.version import register as _register_version  # noqa: E402
from repolens.cli.warm import register as _register_warm  # noqa: E402

_register_version(cli)
_register_init(cli)
_register_doctor(cli)
_register_reindex(cli)
_register_serve(cli)
_register_warm(cli)
```

- [ ] **Step 13.5: Run + verify pass**

```bash
.venv/Scripts/python.exe -m pytest tests/cli/test_warm.py -v
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m ruff check src tests
```

Expected: 2 passed; full suite green; ruff clean.

- [ ] **Step 13.6: Commit**

```bash
git add src/repolens/cli/warm.py src/repolens/cli/main.py tests/cli/test_warm.py
git -c user.email=aniru@local -c user.name=Aniru commit -m "feat(cli): 'repolens warm' eagerly enqueues symbols for L2 generation"
```

---

## Task 14: Integration test + dogfooding + README

**Files:**
- Create: `tests/integration/test_l2_e2e.py`
- Modify: `README.md`

End-to-end: open store, seed L2 manually for one symbol, query `drill@2` over MCP — verify the summary comes back. (We don't drive a real Ollama in CI; that would require an LLM model.) Then dogfood manually if Ollama is installed locally.

- [ ] **Step 14.1: Write the integration test**

Create `tests/integration/test_l2_e2e.py`:

```python
"""End-to-end: seeded L2 entry surfaces through MCP drill tool."""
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
async def test_drill_level_2_returns_seeded_l2_summary_via_mcp(
    tiny_repo_path: Path, tmp_path: Path,
):
    work = tmp_path / "l2_e2e"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    # Seed L2 directly for the authenticate symbol.
    from repolens.store.connection import open_store
    from repolens.store.writes import upsert_semantic_cache
    conn = open_store(work / ".repolens" / "index.db")
    try:
        ch = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()["content_hash"]
        upsert_semantic_cache(
            conn, content_hash=ch,
            summary="The auth gateway. Validates credentials.",
            role_tags=["auth", "validator"], side_effects=["db_read"],
            confidence=0.92, generated_at=1, generator_model="ollama:qwen2.5:7b",
        )
        conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
        conn.commit()
    finally:
        conn.close()

    # Talk to the server via MCP. Use --no-l2 so the worker doesn't try to
    # contact a (nonexistent) Ollama in CI.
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
                "drill",
                {"qualified_name": "pkg.auth.authenticate", "level": 2},
            )
            text = result.content[0].text if result.content else ""
            assert "The auth gateway" in text or "Validates credentials" in text
```

- [ ] **Step 14.2: Run the integration test**

```bash
.venv/Scripts/python.exe -m pytest tests/integration/test_l2_e2e.py -v -m integration
```

Expected: 1 passed.

- [ ] **Step 14.3: Run full suite + coverage + ruff**

```bash
.venv/Scripts/python.exe -m pytest -q 2>&1 | tail -3
.venv/Scripts/python.exe -m pytest --cov=src/repolens --cov-report=term 2>&1 | tail -25
.venv/Scripts/python.exe -m ruff check src tests
```

Expected: full suite green; coverage ≥ 85%; ruff clean.

- [ ] **Step 14.4: Update the README**

Replace `D:/project_something/README.md` with:

```markdown
# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 04 (L2 lazy semantic cache) complete. See [docs/plans](docs/plans).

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
(default `qwen2.5:7b`), `repolens serve` starts a background worker that
populates L2 summaries on demand. Tools that use L2 (`compositional`'s
`role_tags`, `conceptual`'s summary search, `drill@level=2`,
`repo_overview`'s `framework_signals`) become richer as the cache fills.

Without Ollama, `repolens serve` prints a warning to stderr and runs without
L2; the same tools fall back to structural-only behavior.

Override the Ollama endpoint or model via env vars:
- `REPOLENS_OLLAMA_URL` (default `http://localhost:11434`)
- `REPOLENS_OLLAMA_MODEL` (default `qwen2.5:7b`)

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
`changes_since`, `drill`, `repo_overview`. See
[the spec](docs/specs/2026-05-10-repolens-design.md) §3 for argument shapes.

## Roadmap

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | done | diff-driven updates, post-commit hooks |
| 03 — MCP server + 7 tools | done | AI consumption surface (FastMCP stdio) |
| 04 — L2 lazy semantic cache | done | Ollama-backed summaries, lazy generation |
| 05 — Structural delta computer | upcoming | rich `changes_since` (renames + signature changes) |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

(L3 embeddings: deferred to post-v1; FTS5 over L2 summaries handles `conceptual` queries today.)

## License

MIT.
```

- [ ] **Step 14.5: Dogfooding (manual diagnostic)**

Manual exercise — DO NOT block the task on this. Document anything surprising in a fix-up commit.

```bash
cd "D:/project_something"
rm -rf .repolens
.venv/Scripts/python.exe -m repolens init --repo .
.venv/Scripts/python.exe -m repolens warm --repo .
# In one terminal (with Ollama running locally):
.venv/Scripts/python.exe -m repolens serve --repo .
# In another terminal: write a small Python REPL script that calls
# drill(level=2) on a few symbols and watches the summaries fill in.
# After ~30 seconds, verify queue draining via:
.venv/Scripts/python.exe -c "
import sqlite3
conn = sqlite3.connect('.repolens/index.db')
print('cached:', conn.execute('SELECT COUNT(*) FROM semantic_cache').fetchone()[0])
print('queued:', conn.execute('SELECT COUNT(*) FROM l2_queue WHERE attempts < 5').fetchone()[0])
"
```

If Ollama isn't installed: skip this. The integration test in 14.1 doesn't depend on Ollama.

- [ ] **Step 14.6: Commit**

```bash
git add tests/integration/test_l2_e2e.py README.md
git -c user.email=aniru@local -c user.name=Aniru commit -m "test(integration): L2 cache surfaces through MCP drill@2 + Plan 04 README"
```

---

## Plan 04 — Done

After Task 14, you should have:
- 14 tasks completed, ~25-30 commits.
- New packages: `semantic/` (ollama, prompt, generator, cache, queue helpers, worker).
- New CLI: `repolens warm`.
- Schema bumped to v4 (forward migration v3→v4 adds three tables).
- All seven MCP tools fully populated when Ollama is available; graceful degradation when it isn't.
- Test count up to ~165-175; coverage ≥ 85%; ruff clean.

**What ships at end of Plan 04:** `repolens serve` runs the L2 worker alongside the MCP server. The AI's `drill(level=2)` returns LLM-generated summaries; `compositional(role_tags=["auth"])` filters by semantic role; `conceptual` ranks by L2 summary relevance; `repo_overview` reports framework signals. All without ever calling a cloud LLM.

**What's still deferred:** rich `changes_since` semantic delta (Plan 05); benchmark (Plan 06); polish + demo (Plan 07).
