# repolens — Design Document

**Date:** 2026-05-10
**Status:** Approved (awaiting user review of written spec)
**Author:** Aniru
**License:** MIT

---

## 1. Overview

**repolens** is an open-source, local-first MCP server that gives AI agents **stateful understanding of a codebase across commits**. Every existing AI-coding tool re-discovers the codebase from scratch on each query; repolens lets the AI carry a cursor and ask "what changed since I last looked?" — and gets a structurally compressed delta instead of a re-scan. It also exposes a layered structural+semantic index for cheap structural lookups, and ships with a reproducible benchmark (`repolens-bench`).

### 1.1 Why this exists

The flagship problem repolens solves: **AI agents have no memory of a codebase across queries.** Each invocation pays the full cost of rediscovery — agentic grep walks the repo again; embedding tools rebuild context per question. There is no protocol by which an agent says "I last looked at this repo at commit `abc`; tell me what's relevant since then."

repolens is the protocol. The `changes_since(commit)` tool is the flagship — it returns a tiny structural delta (renamed symbols, new edges, changed signatures) instead of a multi-thousand-token text diff.

The supporting architecture earns its keep by serving that flagship and a small set of cheap structural queries. Existing AI-coding tools conflate two distinct kinds of code information into a single retrieval mechanism:

- **Structural** — symbols, calls, imports, types. Deterministic. Computable exactly.
- **Semantic** — "this is the rate limiter", "this validates input", "this is auth". Interpretive.

Embedding-based tools (Cursor, Continue, Cody) handle semantic well but are wrong on structural questions. AST/grep-based tools (aider, ctags) handle structural well but are blind to semantic. Agentic-grep (Claude Code default) gets both but pays full token cost on every query, every time.

repolens separates the two layers, routes queries to the right one, and adds a third dimension nobody else does: **time** (stateful cursors, structural deltas).

### 1.2 In scope for v1

- stdio MCP server exposing 7 specialized tools (the flagship being `changes_since`)
- Polyglot tree-sitter syntactic index (functions, classes, imports — for any tree-sitter-supported language)
- Deep semantic index for **Python only** (resolved call graph, cross-file symbol resolution via Jedi — best-effort, fail-soft, see §2.4 cost cap)
- Git-hook driven incremental updates + manual `repolens reindex`
- L2 lazy semantic cache with **constrained role-tag enum** (see §2.2)
- `conceptual` query backed by **SQLite FTS5 + role-tag JOIN** (keyword-fuzzy; no embeddings in v1)
- `repolens-bench` — adversarial, pre-registered, tokens-per-correct benchmark, runnable locally via Ollama
- Local SQLite-backed index, no daemon, no cloud, no API keys required
- Tested against Claude Code + Claude Desktop; documented for any spec-compliant MCP client

### 1.3 Explicitly out of scope for v1

- Web UI / visual graph explorer
- File-watcher / always-on daemon
- Languages beyond Python at the semantic layer
- Cloud sync, multi-user, auth, hosted version
- IDE plugins (Cursor, VS Code) — MCP is the only integration surface
- Cross-repo indexing (one repo at a time)
- Edit / write / execute tools — repolens is read-only
- Premium tier or paid features (project is OSS, MIT, no monetization plan)
- **L3 embeddings — cut from v1.** The structural-delta + content-hashed L2 + FTS5 conceptual lookup are the differentiators; embeddings add scope and dependencies without serving the flagship story. Move to v2 if benchmark shows clear gap on conceptual queries.

### 1.4 Success criteria (gates v1 ship)

- All unit + integration tests pass
- `repolens-bench` runs end-to-end on all 4 fixture repos, all 4 baseline tools
- **Tokens-per-correct-answer** (primary metric — see §8.4):
  - On `delta` category: **≥ 50× better** than every baseline (this is the flagship; the moat lives here)
  - On `pinpoint` and `compositional` categories: **≥ 5× better** than every baseline
  - On `conceptual` category: **competitive — within 2×** of the best baseline (we lose some semantic recall by skipping embeddings; that's an honest trade)
- **Accuracy** (regex-judged):
  - Structural categories (`pinpoint`, `compositional`, `delta`): **≥ Claude Code**
  - Conceptual category: **≥ 90% of Claude Code accuracy** (we accept losing some recall for the L3 cut)
- The benchmark report **publishes the categories where repolens loses** — honesty is a credibility multiplier
- First-index time on a 5k-file repo < 60s
- Incremental reindex on a 20-file commit < 1s
- No crashes on a "torture test" repo (intentionally malformed Python, deeply nested, circular imports)
- Adversarial-question subset (≥ 30% of bench questions; see §8.5) shows repolens degrading gracefully — never silently wrong

---

## 2. Architecture

### 2.1 Component diagram

```
┌─────────────────────────────────────────────────────────┐
│  repolens CLI                                           │
│  ├── repolens init      (set up git hooks, build index) │
│  ├── repolens reindex   (full or incremental)           │
│  ├── repolens serve     (start MCP stdio server)        │
│  └── repolens bench     (run repolens-bench)            │
└─────────────────────────────────────────────────────────┘
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
  ┌──────────┐      ┌──────────┐      ┌──────────┐
  │ Indexer  │ ───► │  Store   │ ◄─── │   MCP    │
  │          │      │ (SQLite) │      │  Server  │
  └──────────┘      └──────────┘      └──────────┘
```

### 2.2 Two-layer index (v1)

```
   ┌─────────────────────────────────────────────────────────┐
   │                    MCP Tools (Router)                   │
   │  pinpoint │ callers │ compositional │ conceptual │      │
   │  changes_since │ drill │ repo_overview                  │
   └────┬─────────┬──────────────┬─────────────┬────────┬────┘
        │         │              │             │        │
        ▼         ▼              ▼             ▼        ▼
   ┌────────────────────────────────────────────────────────┐
   │  L2: Semantic Cache    (LLM-generated, lazy)           │
   │  ── structured JSON: enum role_tags, summary, ...      │
   │  ── FTS5 virtual table over `summary` for keyword-fuzzy│
   │  ── KEYED BY CONTENT HASH — reused across commits      │
   ├────────────────────────────────────────────────────────┤
   │  L1: Structural Index  (deterministic, ground truth)   │
   │  ── symbols, calls, types, byte-ranges, provenance     │
   │  ── tree-sitter (any lang) + Jedi (Python deep)        │
   ├────────────────────────────────────────────────────────┤
   │  L0: Source bytes      (the repo @ commit hash)        │
   └────────────────────────────────────────────────────────┘

   (L3 embeddings deferred to v2 — see §1.3)
```

#### L1 — Structural Index (ground truth)

- Built from tree-sitter (any language) + Jedi (Python deep).
- Stores symbols with `(file_path, byte_start, byte_end, content_hash, commit_hash)`.
- Every higher-layer claim resolves down to L1 byte ranges → verifiable provenance.
- Sub-millisecond SQLite indexed lookups.
- Built incrementally on git-hook trigger.

#### L2 — Semantic Cache (the cost lever)

- For each symbol, stores **structured JSON** with **a constrained role-tag enum**:
  ```json
  {
    "summary": "Validates user credentials against the auth backend.",
    "role_tags": ["auth", "validator"],
    "side_effects": ["db_read"],
    "confidence": 0.82
  }
  ```
- **`role_tags` are drawn from a closed enum**, not freeform. v1 enum (~30 values, source of truth in `repolens.constants.ROLE_TAGS`):
  ```
  auth, authz, validator, parser, serializer, formatter,
  http_handler, route_handler, middleware, cli_command,
  db_read, db_write, cache, queue_producer, queue_consumer,
  scheduler, worker, file_io, network_io, crypto,
  config, factory, builder, error_handler, logger,
  fixture, test_helper, migration, entry_point, internal_util
  ```
  The LLM is prompted to pick **0–3 tags** from this list. If nothing fits, it returns `[]` and we treat the symbol as un-tagged. **No "other" with free-text** — that's where noise lives.
- `confidence` ∈ [0, 1] — LLM's self-assessment. Used to deprioritize low-confidence summaries in conceptual lookup.
- Generated by a small local LLM (Ollama default, e.g. Qwen 2.5 7B). Optional API key opt-in for higher-quality generation.
- **Lazy** — populated on first query, not at index time. Most symbols are never queried; eager generation wastes LLM calls.
- **Keyed by L1 content hash, not commit hash.** If `process_payment`'s body doesn't change, its summary is reused across thousands of commits forever. This is the cost moat.
- A SQLite **FTS5 virtual table** over the `summary` text powers `conceptual` queries (BM25 keyword-fuzzy ranking) — no embedding model required.

#### L3 — Embedding Index (deferred to v2)

Cut from v1. Reasoning: the structural-delta + content-hashed L2 + FTS5 conceptual lookup are the differentiators; embeddings add scope and a model dependency without serving the flagship story. If `repolens-bench` shows a meaningful gap on conceptual queries vs. embedding-based baselines, we add L3 in v2.

### 2.3 Why two layers, not one

| Property | Embeddings-only (Cursor) | AST-only (aider) | Agentic grep (Claude Code) | repolens (L1+L2) |
|---|---|---|---|---|
| Structural correctness | Low | High | High | High |
| Semantic recall | High | Low | High | Medium (FTS5; lower than embeddings) |
| Token cost | Low | Very low | Very high | **Very low** |
| Hallucination resistance | Low | High | Medium | **High** (provenance everywhere) |
| Cost stability across commits | Bad (re-embed) | Good | Bad (re-discover) | **Excellent** (content-hashed L2) |
| Stateful across queries | No | No | No | **Yes** (`changes_since`) |

### 2.4 Tech stack

- **Python 3.11+** for orchestration. (Reasoning: Jedi for Python semantics has no Rust equivalent at equivalent quality; for an equally-weighted speed/accuracy goal, Rust would hurt accuracy without meaningfully helping speed since the bottleneck is LLM token throughput, not index lookup.)
- **tree-sitter** (C-backed, via py-tree-sitter) for parsing
- **Jedi** for Python semantic resolution (call graph, types, cross-file references) — **with a hard cost cap, see below**
- **SQLite** with FTS5 for L1 + L2 storage and conceptual lookup
- **Ollama** as default for L2 generation (no API keys required)
- **`mcp` Python SDK** for the MCP server
- **click** for CLI
- **pydantic** for tool schema validation
- **pytest** for testing

**Jedi cost cap (important).** Jedi resolution against real Python code (FastAPI / Django / metaclasses / dynamic imports / monkey-patching) frequently fails or gets stuck. We cap effort:

- Per-file resolution time-budget: **2 seconds**. Exceeded → record symbols with `resolution = 'partial'` and empty call edges; do NOT block the indexer.
- Jedi exceptions are caught and converted to "partial" — the indexer must never crash because Jedi tripped on user code.
- Symbols with `resolution = 'partial'` are still queryable for `pinpoint`, `compositional`, etc.; only `callers` returns degraded results, which the AI can detect via the `resolution` field on the `SymbolRef`.
- Unresolved call edges are still recorded with `callee_name` (the textual identifier at the call site) and `callee_id = NULL`. This means "we know `foo` calls `bar` by name; we couldn't resolve which `bar`." Better than dropping the edge.

This cap is the explicit answer to "Jedi will become a pain point" — we don't avoid Jedi, but we never let Jedi own the indexer's wall-clock or correctness.

### 2.5 Boundaries between modules

- Indexer never touches MCP. MCP never touches the filesystem (only the SQLite store). CLI is a thin orchestrator.
- Each subsystem is independently testable.
- A future alternate frontend (e.g. web UI) could read from the Store without touching the MCP code, and vice versa.

---

## 3. MCP Tool Surface

Seven tools. Each maps to a specific query lane. The AI picks the cheapest tool that fits its question — this makes both the AI's reasoning *and* the index access cheaper.

### 3.1 `pinpoint(name, kind?, in_file?) → SymbolRef | list[SymbolRef]`

Exact symbol lookup. L1 only. Sub-millisecond.

```python
pinpoint(
    name: str,                              # symbol name; fuzzy-matched on miss
    kind: "function" | "class" | "any" = "any",
    in_file: str | None = None,             # optional file scope
) -> SymbolRef | list[SymbolRef]
```

Returns name, file, line range, signature, content_hash, commit_hash.

### 3.2 `callers(symbol, transitive?, limit?) → list[CallSite]`

Who calls this? L1 only.

```python
callers(
    symbol: SymbolRef | str,
    transitive: bool = False,               # 1-hop or full transitive
    limit: int = 50,
) -> list[CallSite]
```

Each `CallSite` includes the caller `SymbolRef` and the call-site byte range.

### 3.3 `compositional(role_tags?, calls_pattern?, in_path?, limit?) → list[SymbolRef]`

JOIN structural + semantic. L1 + L2.

```python
compositional(
    role_tags: list[str] = [],              # e.g. ["auth", "db-write"]
    calls_pattern: str | None = None,       # e.g. "db.*"
    in_path: str | None = None,
    limit: int = 30,
) -> list[SymbolRef]
```

Example: "auth code that hits the DB" → `compositional(role_tags=["auth"], calls_pattern="db.*")`.

### 3.4 `conceptual(query, role_tags?, limit?) → list[SymbolRef]`

Keyword-fuzzy "where is X" lookup, backed by **SQLite FTS5 over L2 summaries** + optional role-tag filter. No embeddings in v1.

```python
conceptual(
    query: str,                             # e.g. "rate limiting"
    role_tags: list[str] | None = None,     # optional enum filter (see §2.2)
    limit: int = 10,
) -> list[SymbolRef]
```

Ranking: SQLite FTS5 BM25 score on summary text, then `confidence` desc as a tiebreaker. Results return with summary excerpts so the AI can verify before drilling.

**Honest limitation:** without embeddings, queries like "the thing that handles user logins" may miss results that don't share keywords with "auth", "login", "credential". We document this clearly in the README and the AI is expected to fall back to `compositional(role_tags=["auth"])` if the keyword query underperforms.

### 3.5 `changes_since(last_commit_hash, scope?) → StructuralDelta` — flagship tool

Structural delta since a cursor. **This is the project's defining feature** — the entire pitch ("AI memory across commits") routes through here.

```python
changes_since(
    last_commit_hash: str,
    scope: "all" | "public_api" = "all",
) -> StructuralDelta | CursorUnknown
```

Returns a compact delta:
```
+ edge: process_payment → audit_log
- edge: User.validate → db.lookup
~ rename: User.validate → User.check_credentials  (7 callers updated)
+ symbol: payments.refund.process_refund (public, 4 callers)
~ signature: charge_card(amount: int) → charge_card(amount: int, idempotency_key: str)
```

Typical delta is 50–200 tokens vs. multi-thousand-token text diff.

#### Stale-cursor contract

When `last_commit_hash` is not in the index's commit history (force-push, different branch, mistyped hash, repo rebuilt), the server **must not silently return a partial or fabricated delta**. It returns a structured `CursorUnknown` response:

```json
{
  "kind": "cursor_unknown",
  "current_head": "<40-char-sha>",
  "reason": "not_in_history" | "older_than_horizon" | "rebuilt",
  "fallback": <RepoOverview>      // from §3.7, capped ~250 tokens
}
```

The AI sees the cursor was rejected, gets a free `repo_overview` to re-anchor, and can decide to take a fresh `last_commit_hash = current_head` for subsequent calls. This is the only safe behavior — silent partial deltas would corrupt the AI's mental model.

#### Index commit-history horizon

The index records the last **N = 200** indexed commits in a `commit_history` meta entry (rolling window). Older cursors → `older_than_horizon`. This caps storage and gives a clear cutoff for what's resolvable.

### 3.6 `drill(symbol, level) → SymbolDetail`

Expand a symbol at a chosen detail level.

```python
drill(
    symbol: SymbolRef,
    level: 1 | 2 | 3,                       # L1 metadata | L2 summary | L0 source
) -> SymbolDetail
```

### 3.7 `repo_overview() → RepoOverview`

Cold-start summary. Capped at ~250 tokens. Lazily generated; cached at L2; regenerated only when public-API delta crosses a threshold.

Includes top-level packages, public surface, framework signals (FastAPI / Django / CLI / library), entry points.

### 3.8 Cross-cutting design choices

- **All return types include `provenance`** — file, byte range, content hash, commit hash. AI can verify any claim.
- **Token-stable output**: every response is bounded; `limit` is enforced server-side; summaries truncate at level boundaries (L1 ~10 tok, L2 ~60 tok). No surprise blowups.
- **No `read_file` tool** — that's the host's job (Claude Code already has it). repolens is for *finding* and *understanding*, not raw IO.
- **No `search_text` tool** — grep is the host's job. We provide what grep can't.
- **No write/edit/execute tools** — repolens is read-only. Edits go through the host.

### 3.9 Session cursor (client-side, stateless server)

The AI passes `last_commit_hash` (and optionally `seen_symbols[]`) on each call. The server is stateless — no session storage, no garbage collection, no liveness tracking. Caching benefits come from content-hashed L2, not server-side session state.

---

## 4. Data Flow

### 4.1 Flow A — First Index (`repolens init`)

```
git repo @ HEAD
      │
      ▼
File walker  ── respects .gitignore + .repolensignore
      │       ── filters to tree-sitter-supported languages
      ▼
Per-file pipeline (parallel via multiprocessing pool)
  ├── tree-sitter parse
  ├── extract symbols + byte ranges
  ├── compute content_hash (sha256 of normalized source)
  └── (Python only) Jedi resolve: imports, call edges, type info
      │
      ▼
SQLite write (single transaction)
  files, symbols, calls, imports, meta(commit_hash, schema_ver)
      │
      ▼
Install git hooks
  .git/hooks/post-commit, post-merge, post-checkout
  each calls: repolens reindex
      │
      ▼
index.db ready
(L2 still empty — populated lazily on first query)
```

**Performance target:** 10k Python files → first index < 60s on a laptop.

### 4.2 Flow B — Incremental update (`repolens reindex`, called by git hook)

```
git hook fires
      │
      ▼
Read meta.last_indexed_commit
git diff --name-status last_indexed..HEAD
      │  (changed_files: A/M/D/R)
      ▼
Compute reverse-deps closure
  for each changed Python file:
    - find symbols defined
    - find callers via L1.calls
    - add their files to "dirty set"
      │
      ▼
Reparse + re-resolve dirty files (same per-file pipeline as init)
      │
      ▼
SQLite UPSERT in single transaction
  - delete symbols from removed/renamed files
  - upsert symbols by (file, name, kind)
  - rebuild call edges for dirty
  - update meta.last_commit
      │
      ▼
INVALIDATE L2 entries where content_hash changed
(other entries reused — this is the moat)
```

**Performance target:** 99% of commits touch <20 files → incremental reindex < 500ms.

#### 4.2.1 Edge cases

- **`git rebase` / `git reset`**: `post-checkout` hook detects commit jump backwards; if drift > 10 commits, or if content_hash mismatch on a sampled set of 5 random indexed files, fall back to full reindex.
- **Files moved (R status)**: preserve symbol identity by content_hash where possible.
- **Untracked / uncommitted files**: not indexed by default. `repolens reindex --include-dirty` opts in. Default-off keeps the model "the index reflects committed truth."

### 4.3 Flow C — Query path (typical: `pinpoint`)

```
AI sends MCP tool_call
      │
      ▼
Router validates input schema (pydantic)
      │
      ▼
SQLite query (indexed)
  WHERE name = ? AND kind = ?
      │
      ▼
For each hit: attach provenance (file, byte_range, content_hash, commit_hash)
If level >= 2: lazy-fetch L2
  on miss → enqueue generation → return None for now (don't block)
      │
      ▼
Truncate to limit, serialize JSON, return via MCP
```

**Critical: lazy L2 doesn't block.** First query for an uncached symbol returns L1 data instantly with `summary: null`. A background worker generates the summary; the next query gets it from cache. Hot path stays fast even on first contact.

### 4.4 Concurrency model

- **Single-writer SQLite.** Git hooks serialize naturally (one commit at a time).
- **MCP server is read-only.** Multiple readers are fine; SQLite WAL mode for concurrent reads while indexer writes.
- **L2 generation worker.** Single background thread per server instance, drains a queue. Crash-safe (queue persists in SQLite).

---

## 5. Storage Schema

SQLite database at `.repolens/index.db` (per-repo, gitignored by default). User can `rm -rf .repolens` to nuke and rebuild.

### 5.1 Tables

```sql
-- Repository metadata
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- Keys: schema_version, last_indexed_commit, l3_enabled, created_at

-- File records
CREATE TABLE files (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    language TEXT NOT NULL,
    last_modified_commit TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_files_path ON files(path);

-- Symbols (L1 ground truth)
CREATE TABLE symbols (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id),
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    kind TEXT NOT NULL,                      -- function | class | method | async_function | property | module
    -- is_public is determined for Python by: leading underscore on name OR qualified_name starts with leading-underscore segment
    signature TEXT,
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    content_hash TEXT NOT NULL,              -- sha256 of normalized source
    commit_hash TEXT NOT NULL,
    is_public INTEGER NOT NULL DEFAULT 1,
    resolution TEXT NOT NULL DEFAULT 'full'  -- full | partial
);
CREATE INDEX idx_symbols_name ON symbols(name);
CREATE INDEX idx_symbols_qname ON symbols(qualified_name);
CREATE INDEX idx_symbols_file ON symbols(file_id);
CREATE INDEX idx_symbols_content_hash ON symbols(content_hash);

-- Call edges (Python-only in v1)
CREATE TABLE calls (
    id INTEGER PRIMARY KEY,
    caller_id INTEGER NOT NULL REFERENCES symbols(id),
    callee_id INTEGER REFERENCES symbols(id), -- NULL if unresolved
    callee_name TEXT NOT NULL,                -- always present, for unresolved
    byte_start INTEGER NOT NULL,
    byte_end INTEGER NOT NULL
);
CREATE INDEX idx_calls_caller ON calls(caller_id);
CREATE INDEX idx_calls_callee ON calls(callee_id);
CREATE INDEX idx_calls_callee_name ON calls(callee_name);

-- Imports
CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id),
    module TEXT NOT NULL,
    imported_name TEXT,
    alias TEXT
);
CREATE INDEX idx_imports_file ON imports(file_id);
CREATE INDEX idx_imports_module ON imports(module);

-- L2 semantic cache (content-hashed, NOT commit-hashed — the cost moat)
CREATE TABLE semantic_cache (
    content_hash TEXT PRIMARY KEY,
    summary TEXT NOT NULL,
    role_tags TEXT NOT NULL,                 -- JSON array; values must come from ROLE_TAGS enum
    side_effects TEXT,                       -- JSON array
    confidence REAL NOT NULL,                -- 0..1, LLM self-report
    generated_at INTEGER NOT NULL,           -- unix timestamp
    generator_model TEXT NOT NULL            -- e.g. "ollama:qwen2.5:7b"
);

-- FTS5 virtual table for `conceptual` keyword-fuzzy search over L2 summaries
CREATE VIRTUAL TABLE semantic_cache_fts USING fts5(
    summary,
    content='semantic_cache',
    content_rowid='rowid',
    tokenize='porter'
);

-- L2 generation queue (crash-safe)
CREATE TABLE l2_queue (
    content_hash TEXT PRIMARY KEY,
    enqueued_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

-- Rolling commit-history window for stale-cursor detection (§3.5)
-- Keeps the most recent N=200 indexed commits in chronological order.
CREATE TABLE commit_history (
    seq         INTEGER PRIMARY KEY,         -- monotonic; older = lower
    commit_hash TEXT UNIQUE NOT NULL,
    indexed_at  INTEGER NOT NULL
);
CREATE INDEX idx_commit_history_hash ON commit_history(commit_hash);

-- (L3 embeddings table deferred to v2 — not present in v1 schema)

-- Errors log (surfaced to user via `repolens doctor`)
CREATE TABLE errors (
    id INTEGER PRIMARY KEY,
    occurred_at INTEGER NOT NULL,
    file_path TEXT,
    error_type TEXT NOT NULL,
    message TEXT NOT NULL,
    traceback TEXT
);
```

### 5.2 Schema migrations

- `meta.schema_version` is checked on every CLI command and MCP server start.
- Migrations are versioned, additive-only where possible.
- If migration fails, the user is prompted: `your index is from schema vN; please run 'repolens reindex --rebuild'`.

---

## 6. Error Handling

**Philosophy: fail loud at boundaries, fail soft inside the index.**

| Failure | Response |
|---|---|
| Malformed source file (parse error) | Skip file, log to `errors` table, continue. **Never abort indexing for one bad file.** |
| Jedi resolution failure (cyclic import, missing module) | Record symbol with `resolution = 'partial'`, leave call edges empty. Better partial than missing. |
| SQLite locked / corrupt | Surface to user with clear "run `repolens reindex --rebuild`" message. Don't silently retry. |
| L2 generation timeout (Ollama unreachable) | Return null summary, requeue with backoff. Index stays usable; only conceptual queries degrade. |
| Git hook fails | **Non-blocking.** Print warning, never block the commit. User can `repolens reindex` manually. |
| MCP tool input fails pydantic validation | Return MCP-protocol error with field-level message. Don't crash the server. |
| Schema migration needed | Auto-migrate on startup; on failure, prompt for `--rebuild`. |
| First-index on huge repo runs out of memory | Stream-process files in batches; never load whole repo into memory. |

**No silent failures, no swallowed exceptions.** Every error path either surfaces to user via clear message or writes to the `errors` table with full traceback. `repolens doctor` surfaces recent errors.

---

## 7. Testing Strategy

Three test layers, mirroring the architecture.

### 7.1 Unit tests (fast, every file)

- Per-module: indexer, store, router, MCP tools, L2 generator, delta computer.
- Mock SQLite with in-memory `:memory:` databases.
- LLM calls in L2 generator mocked with deterministic stubs.
- **Target:** <5s full unit suite, runs on every save.

### 7.2 Integration tests (medium, on PR)

- **Golden-repo fixtures**: 3–4 small real-world Python repos checked in as git submodules, each pinned to a frozen commit.
  - `requests` (subset)
  - A small Flask app
  - A Click-based CLI
- For each fixture: run `repolens init`, then run a fixed set of MCP tool calls, snapshot the JSON output, compare against committed expected output.
- **Incremental reindex test**: index at commit N, fast-forward to commit N+5, verify index byte-equal to a from-scratch index at N+5.

### 7.3 End-to-end (slow, manual + nightly CI)

- Spin up the MCP server stdio process, send real MCP-protocol messages, assert responses.
- The benchmark itself is the most thorough E2E run.

### 7.4 Anti-patterns

- **No mocked tree-sitter, no mocked Jedi.** Both are deterministic and fast — mocking would test our mocks, not reality.

---

## 8. `repolens-bench`

The benchmark IS the marketing. Numbers must be reproducible, defensible, and demoable.

### 8.1 Layout

```
benchmarks/
├── repos/                      # frozen test repos (git submodules)
│   ├── django_subset/          # ~50 files, pinned commit
│   ├── fastapi_app/            # ~30 files
│   ├── flask_blog/             # ~40 files
│   └── click_cli/              # ~20 files
├── questions.yaml              # ~30 hand-written questions
├── tools/                      # tool runners (one per baseline)
│   ├── repolens_runner.py
│   ├── claude_code_runner.py   # uses Claude Code CLI in headless mode
│   ├── aider_runner.py         # uses aider with repo-map only
│   └── grep_runner.py          # raw grep + file read
├── judge.py                    # regex/file-pattern verification
├── runner.py                   # orchestrates: question × repo × tool
├── report.py                   # generates markdown table + JSON results
└── results/                    # YYYY-MM-DD-<git-hash>.json snapshots
```

### 8.2 Question schema

```yaml
- id: q001
  repo: django_subset
  question: "What function validates a user's password during login?"
  expected_symbols: [authenticate, check_password]   # regex patterns; ANY match counts
  expected_files: ["**/auth.py", "**/contrib/auth/**"]
  difficulty: easy   # easy | medium | hard
  category: pinpoint  # pinpoint | conceptual | compositional | delta
  adversarial: false  # see §8.5
  acceptable_answers: 1  # 1 = single correct symbol; >1 = multi-correct accepted
```

### 8.3 Metrics emitted per (question, repo, tool) tuple

- `tokens_in` — tokens sent to the model (prompts + tool results)
- `tokens_out` — tokens generated by the model
- `tokens_total` — sum of in + out
- `correct` — boolean from regex/file judge
- `tool_calls` — count of MCP/grep/etc invocations
- `wall_clock_ms` — informational, not headline

### 8.4 Headline metric: tokens-per-correct-answer

The headline number is **NOT raw token count**. Raw tokens reward giving up early. The honest metric is:

```
tokens_per_correct = sum(tokens_total over all questions in category)
                   / count(questions answered correctly)
```

This penalizes both over-spending AND failing. A tool that uses 1k tokens but is wrong 50% of the time scores 2k tokens-per-correct; a tool using 5k tokens at 100% correct scores 5k. Apples-to-apples.

#### Headline table (README)

```
Question category    | grep   | aider  | claude-code | repolens
─────────────────────┼────────┼────────┼─────────────┼──────────
pinpoint             |  17k/✓ |  4.1k/✓|  7.6k/✓     |  0.5k/✓
compositional        |  66k/✓ | 24k/✓  | 35k/✓       |  3.7k/✓
conceptual           |  53k/✓ | 18k/✓  | 25k/✓       |  4.8k/✓ (FTS5)
delta (post-commit)  |  20k/✓ | 14k/✓  | 20k/✓       |  0.07k/✓ ★
─────────────────────┼────────┼────────┼─────────────┼──────────
adversarial subset   |  44k/✓ | 19k/✓  | 22k/✓       |  6.2k/✓
WHERE WE LOSE        |        |        |             |  see §8.6
```

Numbers are illustrative shape, not promised. Actuals come from real runs. The `★` marks the flagship category.

### 8.5 Adversarial question subset (≥ 30% of bench)

To prevent "designed-for-our-tool" benchmark bias, ≥ 30% of questions must be **adversarial**:

- **Vague phrasing** — "the thing that handles user logins" instead of "the function `authenticate`"
- **Multi-correct answers** — multiple acceptable symbols, must hit any one
- **Negative-knowledge** — "is there code that does X?" where the answer is sometimes "no"
- **Misleading keywords** — questions with words that match unrelated code (e.g. "find the validator" in a repo where `validate_*` functions are everywhere)
- **Categories that hurt repolens** — questions designed to favor embedding-based or grep-based tools (we WANT to show where we lose)
- **Pre-registration** — adversarial questions are committed BEFORE running the benchmark; the commit hash of `questions.yaml` appears in every results file. You cannot tweak questions after seeing scores.

Sourcing: 50% written by us with adversarial intent, 50% from a `community-questions` directory that takes PRs (long-term — a v2 add).

### 8.6 "Where we lose" — published honestly

Every benchmark report includes a `losses.md` section showing every category where repolens ranks worse than at least one baseline. This is published in the README, not buried. Examples of expected losses (until L3 lands):

- **Conceptual queries with no shared keywords** — e.g. "find the part that decides if requests are throttled" against a codebase where the function is named `gate_traffic`. FTS5 misses; embeddings would catch.
- **Questions about runtime behavior** — "what happens when the cache is full?" requires reading code, not retrieving symbols. Claude Code's agentic grep wins here.
- **Codebases with rich docstrings but cryptic identifiers** — embeddings on docstrings beat tag-based retrieval here.

Honesty is the credibility multiplier. Critics dismiss benchmarks where the author claims to win on every dimension; they trust ones that publish their losses.

### 8.7 Reproducibility

- All four tools use the **same local model** (Ollama Qwen 2.5 7B by default) for fair comparison.
- Frozen seeds, frozen repo commits, frozen question set, frozen `questions.yaml` commit hash.
- `repolens bench --tool=repolens --repo=all` is one command, ~20 min on a laptop.
- Results committed to repo under `benchmarks/results/YYYY-MM-DD-<git-hash>.json`.
- README + `losses.md` auto-update from latest committed result via a small generator script.

---

## 9. CLI Surface

```
repolens init                  # build first index, install git hooks
  --no-hooks                   # skip git hook installation

repolens reindex               # incremental
  --rebuild                    # full rebuild from scratch
  --include-dirty              # include uncommitted files

repolens serve                 # start MCP stdio server
  --enable=conceptual          # enable specific tools (otherwise all-on if available)

repolens doctor                # surface errors, schema version, index stats

repolens bench                 # run repolens-bench
  --tool={repolens,grep,aider,claude-code,all}
  --repo={name,all}
  --output=results/...

repolens version               # version + schema version
```

---

## 10. Strategic Notes

### 10.1 The pitch (the one sentence)

> *"Your AI agent forgets your codebase between queries. repolens gives it a commit-aware memory cursor — when it asks again, it gets a 50-token structural delta, not a full re-scan."*

This is the line that goes on the README hero, the demo GIF caption, and any HN/Twitter post. Everything else (token efficiency, layered index, FTS5 conceptual lookup) is supporting evidence for this one claim.

### 10.2 Open source, not SaaS

repolens is MIT-licensed and has no monetization plan. Reasons:

- **Local-first by architecture.** Index lives on the user's machine. There's no cloud workload to charge for.
- **Self-hosting audience.** People configuring MCP servers will not pay for what they can `pip install`.
- **Undefendable at SaaS prices.** Cursor / Copilot / Cody have orders of magnitude more capital.
- **Architectural moat evaporates when source is open.** OSS moats are community + docs + trust.

### 10.3 Strategic role

repolens is a **distribution and credibility asset**, not a competing business. Its value to its author:

- Levels up indexing/MCP/LLM-tooling skills that transfer directly to PointyNuke's diff-driven scanning architecture.
- Creates public credibility as a builder ("ships novel architecture") for PointyNuke fundraising and customer conversations.
- Establishes presence in the AI-tooling community.

The money path stays PointyNuke. repolens is the flywheel.

### 10.4 What gets stars

In ranked priority — the order we'd cut if we ran out of time:

1. **The `changes_since` demo GIF.** A 30-second clip showing an AI burning 18k tokens to re-investigate a codebase after one commit, vs. repolens delivering the same understanding in 70 tokens. **This is the single most important marketing artifact.**
2. **The benchmark numbers + `losses.md`.** Honesty about losses is what makes the wins credible.
3. **A clean README with a fast install.** `pip install repolens && repolens init` working in under a minute.
4. **The novel architectural story** (3 layers, content-hashed L2, query router) — earns the HN comment thread.

Token-efficiency tables alone don't go viral; the delta GIF does.

---

## 11. Ship Estimate

Realistic solo: **6–8 weeks** for v1 with benchmark.

| Phase | Estimate |
|---|---|
| L1 indexer (tree-sitter + Jedi + SQLite + git hooks) | 2–3 weeks |
| L2 lazy cache + structured-JSON generator | 1 week |
| MCP server + 7 tools + router | 1–2 weeks |
| Session cursor + structural-delta computer + commit_history | 1 week |
| `repolens-bench` (4 runners, 30+ questions incl. adversarial, 4 repos) | 1–2 weeks |
| Docs, README, demo GIF, hardening | 1 week |

If anything blows past estimate, the cuts (in order) are:
1. **`compositional` tool** — the AI can fall back to filtering `pinpoint`/`callers` results client-side
2. **`repo_overview` lazy regeneration** — ship with eager generation only on first run
3. **Half the adversarial subset** — keep the 30%-of-bench requirement but on a smaller question set

The flagship `changes_since` and the L1 + L2 + benchmark are non-negotiable.

---

## 12. Open Questions Deferred to v2

Recorded here so they don't get lost; explicitly NOT v1 scope.

- **L3 embeddings layer** — added if `repolens-bench` shows a meaningful gap on conceptual queries vs embedding-based baselines. Schema slot reserved (no embeddings table in v1; add when needed).
- Cross-language semantic indexing (Go, TypeScript, Rust)
- Cross-repo / monorepo workspace indexing
- Hosted team version with shared index
- IDE-direct integrations (VS Code extension)
- Advanced delta semantics (function-level diff trees, behavior-equivalence detection)
- Community-contributed adversarial questions for `repolens-bench` (PR-driven `community-questions/` dir)
- Authoring interface — letting humans annotate L2 to override LLM-generated tags
- Watch mode (file-watcher daemon) — explicitly punted out of v1
- Expanding `ROLE_TAGS` enum — v1 ships with ~30; growing it via community PRs is a v2 governance question
