import json

from repolens.bench.reporter import render_markdown_table, results_to_json
from repolens.bench.types import RunResult


def _r(qid, runner, tokens_in=100, tokens_out=20, correct=True, repo="r", category="pinpoint"):
    return RunResult(
        question_id=qid, runner=runner, repo=repo,
        response="ok", tokens_in=tokens_in, tokens_out=tokens_out,
        tool_calls=1, wall_clock_ms=1000,
        correct=correct, timeout=False, error=None,
    )


def test_render_markdown_table_includes_per_runner_totals():
    results = [
        _r("q1", "grep", tokens_in=1000, tokens_out=200),
        _r("q1", "repolens", tokens_in=200, tokens_out=50),
        _r("q2", "grep", tokens_in=2000, tokens_out=400),
        _r("q2", "repolens", tokens_in=300, tokens_out=80),
    ]
    categories = {"q1": "pinpoint", "q2": "conceptual"}
    md = render_markdown_table(results, categories=categories)
    assert "grep" in md
    assert "repolens" in md
    assert "3600" in md or "3,600" in md
    assert "630" in md


def test_results_to_json_roundtrips():
    results = [
        _r("q1", "grep"),
        _r("q1", "repolens"),
    ]
    blob = results_to_json(results)
    parsed = json.loads(blob)
    assert isinstance(parsed, list)
    assert len(parsed) == 2
    assert parsed[0]["runner"] == "grep"
