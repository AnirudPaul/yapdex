# repolens

Local-first MCP server that gives AI agents a token-efficient semantic codebase index.

**Status:** Plan 01 (L1 indexer foundation) complete. See [docs/plans](docs/plans).

## Try it (developer install)

```bash
git clone <this repo>
cd project_something
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # Windows
# or:                  source .venv/bin/activate && pip install -e ".[dev]"   # Unix
.venv/Scripts/python.exe -m pytest                     # full suite should pass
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
| 05 — L3 embeddings (deferred to v2 if needed) | deferred | conceptual queries via FTS5 in v1 |
| 06 — `repolens-bench` | upcoming | reproducible benchmark vs aider/claude-code/grep |
| 07 — Polish + docs + demo | upcoming | publish + market |

## License

MIT.
