# yapdex

A local-first MCP server that gives an AI coding agent a persistent, commit-aware index of your codebase. The point: stop burning tokens rediscovering the same files every turn.

```bash
yapdex init       # one-time: builds .yapdex/index.db and installs git hooks
yapdex serve      # MCP stdio server
```

Wire it into Claude Desktop or any MCP client and point at any Python repo.

## Does it actually help

Same Ollama model, same 15 hand-written questions, same machine. yapdex agent vs a `grep` agent of the same shape:

### qwen2.5-coder:14b (recommended)

| Category       | grep            | yapdex          |
|----------------|-----------------|-----------------|
| pinpoint       | 29% / 11.3k tok | **43%** / 12.6k |
| compositional  | **67%** / 3.9k  | 33% / 6.8k      |
| conceptual     | 0% / 25.5k      | **40%** / 11.1k |
| **total**      | **27% / 40.8k** | **40% / 30.5k** |

yapdex answers 50% more questions correctly and uses 25% fewer tokens. Most of the win comes from `conceptual` queries (where regex search returns nothing useful) and pinpoint accuracy. On `compositional`, where the answer is a direct symbol name, plain `grep` wins outright. Snapshot in `benchmarks/results/`.

### qwen2.5-coder:7b (cheap mode)

| Category       | grep            | yapdex          |
|----------------|-----------------|-----------------|
| compositional  | 0% / 4.6k       | 0% / 29.8k      |
| conceptual     | 0% / 9.6k       | **20%** / 20.9k |
| pinpoint       | 29% / 14.7k     | **43%** / 25.7k |
| **total**      | **13% / 28.9k** | **27% / 76.4k** |

7B still doubles grep on accuracy but the token cost climbs. Smaller models have less capacity to compose tool calls. The structural index helps less when the model can't use it well. Run 14B if your machine can handle it.

## Reproduce the numbers

```bash
ollama pull qwen2.5-coder:14b
python benchmarks/setup_repos.py
python -m yapdex reindex --rebuild --repo .
python -m yapdex bench --runners grep,yapdex
```

About 25-40 minutes wall-clock at 14B on consumer hardware. Override with `YAPDEX_OLLAMA_MODEL=qwen2.5-coder:7b` to run the 7B version.

## Install

```bash
git clone https://github.com/AnirudPaul/yapdex.git
cd yapdex
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                                 # 255 tests, ~5 min
```

Python 3.11+.

## Use it from an MCP client

Claude Desktop or Claude Code config:

```json
{
  "mcpServers": {
    "yapdex": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["-m", "yapdex", "serve", "--repo", "/absolute/path/to/your/repo"]
    }
  }
}
```

The agent gets seven tools:

- `pinpoint` — find a symbol by name
- `callers` — who calls this function
- `compositional` — symbols matching multiple constraints (role tags, file globs)
- `conceptual` — semantic FTS5 search over LLM-generated summaries
- `changes_since` — structural diff between two commits
- `drill` — symbol source or summary on demand
- `repo_overview` — high-level shape of the codebase

If Ollama is running with `qwen2.5-coder:14b`, the semantic cache populates lazily as the agent asks for it. Without Ollama, the L1 structural tools still work; conceptual search degrades gracefully.

## How it works

Three things stacked:

1. **L1 — structural**: tree-sitter parses every file. Jedi resolves Python call edges. Everything lands in SQLite. Built by `yapdex init`. Kept fresh by a post-commit git hook.
2. **L2 — semantic**: per-symbol LLM summaries with a closed role-tag enum. Generated on demand against local Ollama. Keyed by content hash so they survive non-semantic edits.
3. **Delta computer**: `changes_since(commit_a, commit_b)` returns added/removed symbols, signature changes, call-edge deltas, file moves. The agent re-queries this instead of re-scanning.

Everything is local. No API keys. No cloud calls. Ollama is the only optional dependency, and only for L2.

## What's not in v1

- The bench is 15 questions across 2 repos. Designed for repeatability, not breadth.
- `claude_code` is a stub runner. Plug in your own `ANTHROPIC_API_KEY` to enable.
- Rename detection catches file moves where the def-line is preserved. In-place renames register as add+remove.
- No PyPI release yet. Install from source.

## License

[MIT](LICENSE).
