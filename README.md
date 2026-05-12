# repolens

> Local-first MCP server that gives AI agents a token-efficient, commit-aware semantic index of your codebase. Your agent forgets your code between queries; repolens gives it a memory cursor.

## What it does

repolens runs an MCP stdio server backed by a three-layer index:

- **L1 — structural** (tree-sitter + Jedi): every function, class, import, and call edge in a SQLite database. Built by `repolens init`.
- **L2 — lazy semantic cache** (Ollama-backed): per-symbol LLM summaries, role-tagged from a closed enum, generated on demand and content-hashed so they survive non-semantic edits.
- **Structural delta computer**: `changes_since(commit)` returns a tiny structural diff — added/removed symbols, signature changes, content-hash renames, added/removed call edges. The agent re-queries this instead of re-scanning the codebase.

Seven MCP tools for the agent: `pinpoint`, `callers`, `compositional`, `conceptual`, `changes_since`, `drill`, `repo_overview`.

## The numbers — repolens vs grep, same model, same machine

Reproducible benchmark: 15 hand-written questions across `click @ 8.1.7` and repolens itself, both runners use the same local Ollama model under the same ReAct agent loop. Token counts are LLM-reported (Ollama's `prompt_eval_count` + `eval_count`); accuracy is regex/glob-judged against expected symbols + files.

### qwen2.5-coder:14b — recommended

| Category | grep | repolens |
|---|---|---|
| compositional | 3935 tok (67%) | 6756 tok (33%) |
| conceptual | 25533 tok (0%) | 11141 tok (40%) |
| pinpoint | 11284 tok (29%) | 12613 tok (43%) |
| **total** | **40752 tok (27%)** | **30510 tok (40%)** |

Snapshot: [`benchmarks/results/2026-05-12-6a9eb54-14b.md`](benchmarks/results/2026-05-12-6a9eb54-14b.md).

**Tokens-per-correct: grep 10.2k vs repolens 5.1k — repolens is 2× more efficient overall.** It's also +48% more accurate on the same hardware (40% vs 27%). The win is concentrated in `conceptual` questions — grep can't answer any of them; repolens scores 40% at half the tokens. On `pinpoint` repolens wins on accuracy at near-identical cost. On `compositional` grep wins because regex search hits direct names; this is a real per-category loss and worth knowing before you adopt repolens.

### qwen2.5-coder:7b — honest small-model comparison

| Category | grep | repolens |
|---|---|---|
| compositional | 4642 tok (0%) | 29843 tok (0%) |
| conceptual | 9568 tok (0%) | 20857 tok (20%) |
| pinpoint | 14676 tok (29%) | 25684 tok (43%) |
| **total** | **28886 tok (13%)** | **76384 tok (27%)** |

Snapshot: [`benchmarks/results/2026-05-12-6a9eb54-7b.md`](benchmarks/results/2026-05-12-6a9eb54-7b.md).

At 7B, the indexer's value is muted: repolens still doubles grep's accuracy (27% vs 13%), but at 2.6× the token cost. The smaller model has less capacity to compose multi-tool reasoning. Recommendation: use a 14B-class model for production; 7B is functional for development but the structural indexing's payoff is smaller.

### Reproduce

```bash
ollama pull qwen2.5-coder:14b
python benchmarks/setup_repos.py
python -m repolens reindex --rebuild --repo .
python -m repolens reindex --rebuild --repo benchmarks/repos/click
python -m repolens bench --runners grep,repolens
```

The full bench takes ~25-40 min on consumer hardware at 14B. Override the model with `REPOLENS_OLLAMA_MODEL=qwen2.5-coder:7b` to reproduce the 7B run.

## Install + quickstart

```bash
git clone https://github.com/AnirudPaul/repolens.git
cd repolens
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pytest    # 255 tests, 1 skipped — should be green

# Index your own repo:
cd /path/to/your/python/repo
python -m repolens init               # builds .repolens/index.db; installs git hooks
python -m repolens serve              # MCP stdio server
```

If Ollama is running with `qwen2.5-coder:14b` (or `:7b`) pulled, the L2 semantic cache populates lazily on demand. Without Ollama, L2-dependent MCP tools degrade gracefully — L1 (structural) still works.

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

## What ships in v1

| Plan | Status | Description |
|---|---|---|
| 01 — L1 indexer foundation | done | `repolens init` builds a queryable SQLite index |
| 02 — Incremental reindex + git hooks | done | diff-driven updates, post-commit / post-merge / post-checkout hooks |
| 03 — MCP server + 7 tools | done | FastMCP stdio server |
| 04 — L2 lazy semantic cache | done | Ollama-backed summaries, closed role-tag enum |
| 05 — Structural delta computer | done | rich `changes_since` with rename + signature detection |
| 06 — repolens-bench | done | reproducible benchmark vs grep |
| 07 — Launch polish | done | this release |

## Honest limitations (carried into v1)

- **The benchmark is 15 questions across 2 repos.** Designed for repeatability over breadth. The `compositional` category in particular reveals a real per-category loss against grep — direct-name questions favor regex search. v1.1 will broaden the bench and likely redesign compositional questions to require genuine multi-file reasoning.
- **The "≥5× tokens-per-correct" gate from the design spec is missed.** Actual win at 14B is ~2× on tokens-per-correct overall; the per-category breakdown above is the real story.
- **`claude_code` runner is a stub.** Claude Code requires `ANTHROPIC_API_KEY`. Anyone with a key can subclass `ClaudeCodeRunner`.
- **`aider` runner is dropped from v1.** Aider opens browser tabs on unknown models, breaking unattended benchmarking. v1.1 will either configure litellm correctly or ship a different fairness baseline.
- **Rename detection only catches file moves** where the def-line is preserved (content_hash hits). In-place renames where `def foo` becomes `def bar` register as add+remove rather than rename. Documented Plan-05 caveat.
- **No PyPI package yet.** `pip install -e .` from clone only. Will ship to PyPI based on early feedback.
- **Three minor code-review concerns ship unfixed**: grep tool regex safety (10s timeout caps blast radius), aider chat-history pollution into bench repo, missing CLI happy-path test. Tracked in v1.1 backlog.

These are listed here, not buried in a changelog — honesty as a credibility multiplier.

## License

[MIT](LICENSE).
