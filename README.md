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
