from pathlib import Path
from unittest.mock import MagicMock

from repolens.bench.runners.grep_runner import GrepRunner
from repolens.bench.types import Question


def _mock_client_returning(responses):
    """Mock OllamaClient.chat to return these in order."""
    seen = {"i": 0}
    client = MagicMock()

    def chat(messages):
        i = seen["i"]
        seen["i"] += 1
        return {
            "message": {"content": responses[i]},
            "prompt_eval_count": 50, "eval_count": 10,
        }
    client.chat.side_effect = chat
    return client


def test_grep_runner_returns_run_result(tiny_repo_path: Path):
    """The runner integrates agent + grep + judge correctly."""
    client = _mock_client_returning([
        'TOOL: grep {"pattern": "authenticate"}',
        "ANSWER: authenticate is in pkg/auth.py",
    ])
    runner = GrepRunner(client=client, model="qwen2.5:7b")
    q = Question(
        id="q1", repo="tiny", category="pinpoint", difficulty="easy",
        question="Where is authenticate defined?",
        expected_symbols=[r"\bauthenticate\b"],
        expected_files=["**/auth.py"],
    )
    result = runner.run(q, repo_path=tiny_repo_path)
    assert result.runner == "grep"
    assert result.question_id == "q1"
    assert result.tokens_in == 100
    assert result.tokens_out == 20
    assert result.tool_calls == 1
    assert result.correct is True


def test_grep_runner_marks_incorrect_when_response_misses_expected(tiny_repo_path):
    client = _mock_client_returning([
        "ANSWER: i don't know",
    ])
    runner = GrepRunner(client=client, model="qwen2.5:7b")
    q = Question(
        id="q2", repo="tiny", category="pinpoint", difficulty="easy",
        question="Where is authenticate?",
        expected_symbols=[r"\bauthenticate\b"],
    )
    result = runner.run(q, repo_path=tiny_repo_path)
    assert result.correct is False
    assert result.tool_calls == 0
