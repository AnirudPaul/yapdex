# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 06 (benchmark) complete. See [docs/plans](docs/plans) and [benchmarks/](benchmarks/).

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

`changes_since` returns structural deltas — added/removed symbols, signature
changes, added/removed call edges, content-hash renames. See plan-05 docs for
the v1 rename-detection caveat (content_hash includes the def line).

## Reproducible benchmark vs aider + grep

```bash
ollama pull qwen2.5:7b           # one-time
python benchmarks/setup_repos.py # one-time: clone click@frozen-sha
python -m repolens bench         # ~10-20 min on a laptop; writes benchmarks/results/<date>-<sha>.{md,json}
```

All three runners (`grep`, `aider`, `repolens`) use the same local Ollama
model for an apples-to-apples comparison. `claude_code` is a stub — Claude
Code requires `ANTHROPIC_API_KEY`; subclass `ClaudeCodeRunner` in your fork
to enable.

Latest results live in [`benchmarks/results/`](benchmarks/results/).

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
| 05 — Structural delta computer | done | rich `changes_since` |
| 06 — `repolens-bench` | done | reproducible benchmark vs aider/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
