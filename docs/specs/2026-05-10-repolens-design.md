# repolens — Design Document

**Date:** 2026-05-10
**Status:** Approved (awaiting user review of written spec)
**Author:** Aniru
**License:** MIT

---

## 1. Overview

**repolens** is an open-source, local-first MCP server that gives AI agents a token-efficient, semantic map of a codebase. It re-indexes incrementally on every git commit. It ships with a reproducible benchmark (`repolens-bench`) that compares its token cost against Claude Code's default tools, aider's repo-map, and raw grep on a fixed set of real-world questions across real-world repos.

### 1.1 Why this exists

Existing AI-coding tools conflate two distinct kinds of code information into a single retrieval mechanism:

- **Structural** — symbols, calls, imports, types. Deterministic. Computable exactly.
- **Semantic** — "this is the rate limiter", "this validates input", "this is auth". Interpretive.

Embedding-based tools (Cursor, Continue, Cody) handle semantic well but are wrong on structural questions. AST/grep-based tools (aider, ctags) handle structural well but are blind to semantic. Agentic-grep (Claude Code default) gets both but pays full token cost on every query.

repolens separates the two layers and routes queries to the right one — and treats the AI as a stateful client whose understanding of a codebase persists across queries via session cursors and structural deltas.

### 1.2 In scope for v1

- stdio MCP server exposing 6 specialized tools
- Polyglot tree-sitter syntactic index (functions, classes, imports — for any tree-sitter-supported language)
- Deep semantic index for **Python only** (resolved call graph, cross-file symbol resolution via Jedi)
- Git-hook driven incremental updates + manual `repolens reindex`
- `repolens-bench` — token-efficiency benchmark with regex-based accuracy gating, runnable locally via Ollama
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

### 1.4 Success criteria (gates v1 ship)

- All unit + integration tests pass
- `repolens-bench` runs end-to-end on all 4 fixture repos, all 4 baseline tools
- repolens beats all baselines on token cost in **every** category (not just average)
- repolens accuracy ≥ claude-code in **every** category
- First-index time on a 5k-file repo < 60s
- Incremental reindex on a 20-file commit < 1s
- No crashes on a "torture test" repo (intentionally malformed Python, deeply nested, circular imports)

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

### 2.2 Three-layer index

```
   ┌─────────────────────────────────────────────────────────┐
   │                    MCP Tools (Router)                   │
   │  pinpoint │ callers │ compositional │ conceptual │      │
   │  changes_since │ drill │ repo_overview                  │
   └────┬─────────┬──────────────┬─────────────┬────────┬────┘
        │         │              │             │        │
        ▼         ▼              ▼             ▼        ▼
   ┌────────────────────────────────────────────────────────┐
   │  L3: Embedding Index   (fuzzy candidate-finder, opt-in)│
   │  ── embeddings of L2 summaries (not raw code)          │
   ├────────────────────────────────────────────────────────┤
   │  L2: Semantic Cache    (LLM-generated, lazy)           │
   │  ── structured JSON: role_tags, summary, caller-context│
   │  ── KEYED BY CONTENT HASH — reused across commits      │
   ├────────────────────────────────────────────────────────┤
   │  L1: Structural Index  (deterministic, ground truth)   │
   │  ── symbols, calls, types, byte-ranges, provenance     │
   │  ── tree-sitter (any lang) + Jedi (Python deep)        │
   ├────────────────────────────────────────────────────────┤
   │  L0: Source bytes      (the repo @ commit hash)        │
   └────────────────────────────────────────────────────────┘
```

#### L1 — Structural Index (ground truth)

- Built from tree-sitter (any language) + Jedi (Python deep).
- Stores symbols with `(file_path, byte_start, byte_end, content_hash, commit_hash)`.
- Every higher-layer claim resolves down to L1 byte ranges → verifiable provenance.
- Sub-millisecond SQLite indexed lookups.
- Built incrementally on git-hook trigger.

#### L2 — Semantic Cache (the cost lever)

- For each symbol, stores **structured JSON**:
  ```json
  {
    "summary": "Validates user credentials against the auth backend.",
    "role_tags": ["auth", "validator"],
    "caller_context": "Called from login_view and api_authenticate.",
    "side_effects": ["db_read"]
  }
  ```
- Generated by a small local LLM (Ollama default, e.g. Qwen 2.5 7B). Optional API key opt-in for higher-quality generation.
- **Lazy** — populated on first query, not at index time. Most symbols are never queried; eager generation wastes LLM calls.
- **Keyed by L1 content hash, not commit hash.** If `process_payment`'s body doesn't change, its summary is reused across thousands of commits forever. This is the cost moat.
- Free-text `summary` field also feeds embeddings for L3.

#### L3 — Embedding Index (opt-in)

- Embeddings of L2 `summary` field, NOT raw code (better signal-to-noise).
- Used only for `conceptual` queries — never produces final answers; surfaces candidates that L1 verifies.
- **Optional in v1** — ships disabled by default; user enables with `repolens init --embeddings`.
- Local embedding model (e.g. `nomic-embed-text` via Ollama).

### 2.3 Why three layers, not one

| Property | Embeddings-only (Cursor) | AST-only (aider) | Agentic grep (Claude Code) | repolens (3-layer) |
|---|---|---|---|---|
| Structural correctness | Low | High | High | High |
| Semantic recall | High | Low | High | High |
| Token cost | Low | Very low | Very high | **Very low** |
| Hallucination resistance | Low | High | Medium | **High** (provenance everywhere) |
| Cost stability across commits | Bad (re-embed) | Good | Bad (re-discover) | **Excellent** (content-hashed L2) |

### 2.4 Tech stack

- **Python 3.11+** for orchestration. (Reasoning: Jedi for Python semantics has no Rust equivalent at equivalent quality; for an equally-weighted speed/accuracy goal, Rust would hurt accuracy without meaningfully helping speed since the bottleneck is LLM token throughput, not index lookup.)
- **tree-sitter** (C-backed, via py-tree-sitter) for parsing
- **Jedi** for Python semantic resolution (call graph, types, cross-file references)
- **SQLite** with FTS5 for L1 + L2 storage
- **Ollama** as default for L2 generation + L3 embeddings (no API keys required)
- **`mcp` Python SDK** for the MCP server
- **click** for CLI
- **pydantic** for tool schema validation
- **pytest** for testing

### 2.5 Boundaries between modules

- Indexer never touches MCP. MCP never touches the filesystem (only the SQLite store). CLI is a thin orchestrator.
- Each subsystem is independently testable.
- A future alternate frontend (e.g. web UI) could read from the Store without touching the MCP code, and vice versa.

---

## 3. MCP Tool Surface

Six tools. Each maps to a specific query lane. The AI picks the cheapest tool that fits its question — this makes both the AI's reasoning *and* the index access cheaper.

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

### 3.4 `conceptual(query, limit?) → list[SymbolRef]`

Fuzzy "where is X" lookup. L3 → L2 → L1. Only available if L3 is enabled.

```python
conceptual(
    query: str,                             # e.g. "rate limiting"
    limit: int = 10,
) -> list[SymbolRef]
```

If L3 disabled, returns a structured error directing the AI to use `compositional` with role_tags.

### 3.5 `changes_since(last_commit_hash, scope?) → StructuralDelta`

Structural delta since a cursor. The novel-angle tool.

```python
changes_since(
    last_commit_hash: str,
    scope: "all" | "public_api" = "all",
) -> StructuralDelta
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
(L2 / L3 still empty — populated lazily on first query)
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
    role_tags TEXT NOT NULL,                 -- JSON array
    caller_context TEXT,
    side_effects TEXT,                       -- JSON array
    generated_at INTEGER NOT NULL,           -- unix timestamp
    generator_model TEXT NOT NULL            -- e.g. "ollama:qwen2.5:7b"
);

-- L2 generation queue (crash-safe)
CREATE TABLE l2_queue (
    content_hash TEXT PRIMARY KEY,
    enqueued_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

-- L3 embeddings (opt-in)
CREATE TABLE embeddings (
    content_hash TEXT PRIMARY KEY REFERENCES semantic_cache(content_hash),
    vector BLOB NOT NULL,                    -- packed float32
    model TEXT NOT NULL,                     -- e.g. "ollama:nomic-embed-text"
    dim INTEGER NOT NULL
);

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
  expected_symbols: [authenticate, check_password]   # regex patterns
  expected_files: ["**/auth.py", "**/contrib/auth/**"]
  difficulty: easy   # easy | medium | hard
  category: pinpoint  # pinpoint | conceptual | compositional | delta
```

### 8.3 Metrics emitted per (question, repo, tool) tuple

- `tokens_in` — tokens sent to the model (prompts + tool results)
- `tokens_out` — tokens generated by the model
- `correct` — boolean from regex/file judge
- `tool_calls` — count of MCP/grep/etc invocations
- `wall_clock_ms` — informational, not headline

### 8.4 Headline output (README table + GIF)

```
Question category    | grep | aider | claude-code | repolens
─────────────────────┼──────┼───────┼─────────────┼──────────
pinpoint             | 12k  |  3.2k | 6.8k        | 0.4k  ✓
conceptual           | 38k  | 14k   | 22k         | 2.1k  ✓
compositional        | 47k  | 19k   | 31k         | 3.4k  ✓
delta (post-commit)  | 14k  | 11k   | 18k         | 0.06k ✓
overall avg          | 28k  | 12k   | 19k         | 1.5k
accuracy             | 71%  | 78%   | 89%         | 92%
```

(Numbers are illustrative shape, not promised values. Actuals come from real runs.)

### 8.5 Reproducibility

- All four tools use the **same local model** (Ollama Qwen 2.5 7B by default) for fair comparison.
- Frozen seeds, frozen repo commits, frozen question set.
- `repolens bench --tool=repolens --repo=all` is one command, ~20 min on a laptop.
- Results committed to repo under `benchmarks/results/YYYY-MM-DD-<git-hash>.json`.
- README auto-updates from latest committed result via a small generator script.

---

## 9. CLI Surface

```
repolens init                  # build first index, install git hooks
  --embeddings                 # opt-in to L3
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

### 10.1 Open source, not SaaS

repolens is MIT-licensed and has no monetization plan. Reasons:

- **Local-first by architecture.** Index lives on the user's machine. There's no cloud workload to charge for.
- **Self-hosting audience.** People configuring MCP servers will not pay for what they can `pip install`.
- **Undefendable at SaaS prices.** Cursor / Copilot / Cody have orders of magnitude more capital.
- **Architectural moat evaporates when source is open.** OSS moats are community + docs + trust.

### 10.2 Strategic role

repolens is a **distribution and credibility asset**, not a competing business. Its value to its author:

- Levels up indexing/MCP/LLM-tooling skills that transfer directly to PointyNuke's diff-driven scanning architecture.
- Creates public credibility as a builder ("ships novel architecture") for PointyNuke fundraising and customer conversations.
- Establishes presence in the AI-tooling community.

The money path stays PointyNuke. repolens is the flywheel.

### 10.3 What gets stars

The benchmark numbers + the structural-delta GIF. Both are explicit deliverables of v1.

---

## 11. Ship Estimate

Realistic solo: **6–8 weeks** for v1 with benchmark.

| Phase | Estimate |
|---|---|
| L1 indexer (tree-sitter + Jedi + SQLite + git hooks) | 2–3 weeks |
| L2 lazy cache + structured-JSON generator | 1 week |
| MCP server + 6 tools + router | 1–2 weeks |
| Session cursor + structural-delta computer | 1 week |
| `repolens-bench` (4 runners, 30 questions, 4 repos) | 1–2 weeks |
| Docs, README, demo GIF, hardening | 1 week |

If anything blows past estimate, **L3 (embeddings) is the first cut.** It's already opt-in; v1 ships fine without it.

---

## 12. Open Questions Deferred to v2

Recorded here so they don't get lost; explicitly NOT v1 scope.

- Cross-language semantic indexing (Go, TypeScript, Rust)
- Cross-repo / monorepo workspace indexing
- Hosted team version with shared index
- IDE-direct integrations (VS Code extension)
- Advanced delta semantics (function-level diff trees, behavior-equivalence detection)
- Authoring interface — letting humans annotate L2 to override LLM-generated tags
- Watch mode (file-watcher daemon) — explicitly punted out of v1
