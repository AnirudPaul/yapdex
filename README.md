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
# dogfood touch 1778422479
# dogfood touch 1778422837
