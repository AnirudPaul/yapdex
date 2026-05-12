# Plan 07 — Launch Polish (lean tier) — Design

**Date:** 2026-05-12
**Status:** approved (brainstormed in session 2026-05-12)
**Implementation plan:** `docs/plans/2026-05-12-plan-07-launch.md` (to be written next via the writing-plans skill)

---

## Goal

Ship repolens v1 as a public OSS project. Specifically: fix the agent-loop bugs that the Plan-06 dogfood surfaced, produce an honest bench snapshot, write the launch-day artifacts (README, demo GIF, LICENSE), and push to `github.com/AnirudPaul/repolens`. Tag `v0.1.0` on merge.

**Out of scope (deferred to v1.1):** PyPI release, blog post, "Show HN" post, the three minor reviewer concerns from Plan 06 (grep tool regex safety, aider chat-history hygiene, CLI happy-path test), a third bench repo. These wait until we have feedback from the public push.

---

## Why now

Plan 06 merged the benchmark infrastructure. Dogfooding it surfaced two agent-loop parser bugs (case-sensitive `ANSWER` match; `TOOL` always wins over `ANSWER` when both appear in one response) and a weak grep-runner system prompt (the agent emits an `ANSWER:` with zero tool calls). With those bugs the bench numbers are noise, not data. Fixing them is a prerequisite for the public launch — without honest headline numbers, the credibility lever is missing.

---

## Three deliverables, in dependency order

### Deliverable 1 — Bench fixes

Three surgical changes inside `src/repolens/bench/`. Total: ~3 source files touched, ~5 unit tests added. No schema or dependency changes.

**1A — Case-insensitive `ANSWER:` parsing.** In `agent.py::_parse_first`, compile the `ANSWER:` regex with `re.IGNORECASE`. Add unit test: input `"Answer: foo"` → recognized as terminal answer.

**1B — Prefer earliest match between TOOL and ANSWER.** Today the parser checks TOOL first and short-circuits. New rule: if both patterns match, whichever has the lower `.start()` wins. Add unit test for the realistic case `"TOOL: x ...\nAnswer: foo"` — the model intends to answer after using the tool but writes both into one block, and today its answer gets dropped.

**1C — Stronger grep-agent system prompt.** Currently the model gives up after zero tool calls. New prompt:
- Explicit MUST: "You MUST call the `grep` tool at least once before answering."
- Format example: literal `TOOL: grep {"pattern": "..."}` block.
- Few-shot trace: one TOOL → result → ANSWER cycle showing the expected shape.

Mirror the system-prompt strengthening for the repolens runner (different tools, same structural change). Add a unit test asserting both runners' system prompts contain the literal MUST clause.

### Deliverable 2 — Honest dogfood snapshot

1. **Switch default bench model from `qwen2.5:7b` to `qwen2.5-coder:7b`.** Update `src/repolens/constants.py` and `benchmarks/README.md`. Reason: the coder-tuned variant of the same 7B class is more appropriate for a code-question benchmark; it's already widely pulled by users running Ollama; and skipping the `ollama pull qwen2.5:7b` step lowers the reproduction friction.

2. **Full 3-way bench run** outside any sandbox (so `github.com` is reachable for the click clone):
   ```
   python benchmarks/setup_repos.py
   python -m repolens reindex --rebuild --repo .
   python -m repolens bench --runners grep,repolens,aider
   ```
   All three runners use the same Ollama model — apples-to-apples.

3. **Spot-check against the bench gate from the original repolens design spec** (`docs/specs/2026-05-10-repolens-design.md`): tokens-per-correct ≥ 5× better than baselines on `pinpoint`/`compositional`, competitive on `conceptual`. If the gap isn't there, iterate on the system prompts (one more round) before committing the snapshot. Do **not** publish a snapshot that fails the gate — that's worse than no snapshot.

4. **Commit the snapshot** `benchmarks/results/<date>-<sha>.{md,json}` once it passes the gate.

### Deliverable 3 — Launch artifacts

**3A — README rewrite.** Visitor's first 30 seconds. Order:
1. One-sentence pitch.
2. Embedded `docs/demo.gif`.
3. The bench table copied from the snapshot, with a one-line methodology caption.
4. Install / quickstart (`pip install -e ".[dev]"` + `repolens init` + Claude Desktop config).
5. The seven MCP tools, one line each.
6. Roadmap table (Plans 01–07 all marked done; v1.1 deferred items listed honestly).
7. License + contributing pointer.

**3B — MIT `LICENSE` file.** Standard MIT text, `Copyright (c) 2026 Aniru`. `pyproject.toml` already declares MIT — this just makes it official.

**3C — Demo GIF at `docs/demo.gif`.** Side-by-side bench: same `pinpoint` question fired at the grep-agent and the repolens-agent in two terminal panes. Live `TOOL:` / `ANSWER:` output visible. Final frame: the headline tokens-per-correct numbers from the snapshot. Tool: **`vhs`** (charmbracelet/vhs) — produces deterministic GIFs from a `.tape` script. The `.tape` source is committed alongside the GIF for reproducibility. If `vhs` install proves painful, fall back to `asciinema rec` + `agg` for asciinema-to-GIF.

**3D — Public GitHub push.**
- Repo: `github.com/AnirudPaul/repolens`.
- Push the full local commit history (the 6-plan progression is the credibility — visitors who scroll commits see real iteration with TDD discipline and honest reviewer passes).
- Tag `v0.1.0` on the post-Plan-07 merge commit.

---

## Honest limitations carried into v1

These are documented in the README, not fixed:
- Bench is 15 questions across 2 repos. Not exhaustive. Designed for repeatability over breadth. v1.1 broadens.
- `claude_code` runner remains a stub. Anyone with `ANTHROPIC_API_KEY` can subclass.
- Rename detection only catches file moves where the def-line is preserved (Plan-05 limitation).
- No PyPI package in v1. `pip install -e .` from clone only.
- The three minor reviewer concerns (grep tool regex safety, aider chat-history pollution into bench repo, CLI happy-path test) ship un-fixed. They're tracked in the v1.1 backlog.

This list is part of the README, framed as "what we know and chose not to ship." Honesty as credibility multiplier (per `docs/specs/2026-05-10-repolens-design.md`).

---

## Success criteria for Plan 07

- Bench fixes ship; new unit tests pass; full suite stays green.
- Bench numbers, after fixes, hit the gate from `docs/specs/2026-05-10-repolens-design.md` (≥5× on pinpoint/compositional, competitive on conceptual).
- An honest snapshot lives at `benchmarks/results/<date>-<sha>.{md,json}` and is committed.
- README, LICENSE, and demo.gif exist and render correctly on GitHub.
- `github.com/AnirudPaul/repolens` exists publicly with full history and `v0.1.0` tag.
- The repo, viewed cold by a recruiter or professor, communicates a real engineering project in under 60 seconds.

---

## What's deliberately NOT in this plan

- HN post / Show HN draft.
- Blog post.
- PyPI release.
- Landing page beyond the README.
- The three minor reviewer concerns.
- A third benchmark repo.
- Any new MCP tools, schema migrations, or query types.

If feedback from the public push warrants any of these, they become v1.1 items.
