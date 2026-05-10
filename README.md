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
