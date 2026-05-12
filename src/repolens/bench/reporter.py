"""Render bench results as markdown + JSON."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict

from repolens.bench.types import RunResult


def results_to_json(results: list[RunResult]) -> str:
    return json.dumps([asdict(r) for r in results], indent=2)


def render_markdown_table(
    results: list[RunResult],
    *,
    categories: dict[str, str],
) -> str:
    """Render the headline table: rows = category, cols = runner.

    Cells show: `<total_tokens>  (<accuracy>%)`.
    """
    runners = sorted({r.runner for r in results})
    cats = sorted({categories.get(r.question_id, "?") for r in results})

    cell: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for r in results:
        cat = categories.get(r.question_id, "?")
        cell[(cat, r.runner)][0] += r.tokens_in + r.tokens_out
        cell[(cat, r.runner)][1] += 1 if r.correct else 0
        cell[(cat, r.runner)][2] += 1

    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (_cat, runner), (toks, ok, n) in cell.items():
        totals[runner][0] += toks
        totals[runner][1] += ok
        totals[runner][2] += n

    lines: list[str] = []
    header = "| Category | " + " | ".join(runners) + " |"
    sep = "|---|" + "|".join(["---"] * len(runners)) + "|"
    lines.append(header)
    lines.append(sep)
    for cat in cats:
        row = [f"| {cat}"]
        for runner in runners:
            toks, ok, n = cell[(cat, runner)]
            if n == 0:
                row.append("—")
            else:
                acc = round(100 * ok / n)
                row.append(f"{toks} tok ({acc}%)")
        lines.append(" | ".join(row) + " |")
    totals_row = ["| **total**"]
    for runner in runners:
        toks, ok, n = totals[runner]
        if n == 0:
            totals_row.append("—")
        else:
            acc = round(100 * ok / n) if n else 0
            totals_row.append(f"**{toks} tok ({acc}%)**")
    lines.append(" | ".join(totals_row) + " |")
    return "\n".join(lines)
