from unittest.mock import patch

import pytest  # noqa: F401

from repolens.bench.runners.aider_runner import (
    AiderRunner,
    _parse_aider_stdout_tokens,
)
from repolens.bench.types import Question


def test_parse_aider_stdout_tokens_finds_summary():
    """aider prints a summary like:  Tokens: 1,234 sent, 567 received."""
    stdout = "...\n...\nTokens: 1,234 sent, 567 received. Cost: $0.00\n"
    tokens_in, tokens_out = _parse_aider_stdout_tokens(stdout)
    assert tokens_in == 1234
    assert tokens_out == 567


def test_parse_aider_stdout_tokens_handles_missing():
    stdout = "no token info here"
    tokens_in, tokens_out = _parse_aider_stdout_tokens(stdout)
    assert tokens_in == 0
    assert tokens_out == 0


def test_aider_runner_errors_when_aider_not_installed(tmp_path):
    """If shutil.which('aider') returns None, runner emits error gracefully."""
    runner = AiderRunner(model="qwen2.5:7b")
    q = Question(
        id="q1", repo="x", category="pinpoint", difficulty="easy",
        question="?", expected_symbols=["x"],
    )
    with patch("repolens.bench.runners.aider_runner.shutil.which", return_value=None):
        r = runner.run(q, repo_path=tmp_path)
    assert r.error is not None
    assert "aider" in r.error.lower()
    assert r.correct is False
