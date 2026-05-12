from pathlib import Path
from unittest.mock import MagicMock

from yapdex.bench.runners.yapdex_runner import YapDexRunner
from yapdex.bench.types import Question
from yapdex.indexer.orchestrator import full_reindex
from yapdex.util.git import head_commit_hash


def _mock_client_returning(responses):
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


def _seed_indexed(git_python_repo) -> Path:
    repo = git_python_repo()
    full_reindex(
        repo_root=repo,
        db_path=repo / ".yapdex" / "index.db",
        commit_hash=head_commit_hash(repo),
    )
    return repo


def test_yapdex_runner_uses_pinpoint_and_succeeds(git_python_repo):
    repo = _seed_indexed(git_python_repo)
    client = _mock_client_returning([
        'TOOL: pinpoint {"name": "authenticate"}',
        "ANSWER: pkg.auth.authenticate in pkg/auth.py",
    ])
    runner = YapDexRunner(client=client, model="qwen2.5:7b")
    q = Question(
        id="q1", repo="tiny", category="pinpoint", difficulty="easy",
        question="Where is authenticate?",
        expected_symbols=[r"pkg\.auth\.authenticate"],
        expected_files=["**/auth.py"],
    )
    result = runner.run(q, repo_path=repo)
    assert result.runner == "yapdex"
    assert result.correct is True
    assert result.tool_calls == 1


def test_yapdex_runner_handles_no_index_gracefully(tmp_path):
    """Calling yapdex runner on a path without an index → graceful error."""
    client = _mock_client_returning([
        'TOOL: pinpoint {"name": "x"}',
        "ANSWER: gave up",
    ])
    runner = YapDexRunner(client=client, model="qwen2.5:7b")
    q = Question(
        id="q1", repo="empty", category="pinpoint", difficulty="easy",
        question="?", expected_symbols=[r"x"],
    )
    result = runner.run(q, repo_path=tmp_path)
    assert result.runner == "yapdex"
    assert result.correct is False
