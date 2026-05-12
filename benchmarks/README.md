# repolens-bench

Reproducible token-efficiency benchmark comparing repolens vs grep + aider
on hand-written questions across real Python codebases.

## Prerequisites

- Ollama running locally: `ollama serve` then `ollama pull qwen2.5-coder:7b`
- (Optional) `aider-chat` installed: `pip install aider-chat` — required if
  you want the `aider` runner included.

## Run it

```bash
cd <repolens repo root>
python benchmarks/setup_repos.py     # one-time: clone external repos at frozen SHAs
python -m repolens bench             # run all questions × all runners
python -m repolens bench --runners grep,repolens  # subset
```

Results land in `benchmarks/results/YYYY-MM-DD-<sha>.{md,json}`.

## What's NOT in v1

- `claude-code` runner — requires `ANTHROPIC_API_KEY`. The stub raises with
  a clear message; subclass `ClaudeCodeRunner` in your own fork to enable.
- No "warm cache" pre-pass. `repolens warm` is a separate command; if you
  want L2-populated numbers, run it before `repolens bench`.
