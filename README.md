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
| 05 — Structural delta computer | done | rich `changes_since` (signature changes + edges + content-hash renames) |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
