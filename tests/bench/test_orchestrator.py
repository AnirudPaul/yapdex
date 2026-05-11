
from repolens.bench.orchestrator import run_benchmark
from repolens.bench.types import Question, RunResult


class _StubRunner:
    def __init__(self, name: str, correct: bool = True) -> None:
        self.name = name
        self._correct = correct

    def run(self, question, *, repo_path):
        return RunResult(
            question_id=question.id, runner=self.name, repo=question.repo,
            response="stub", tokens_in=50, tokens_out=10,
            tool_calls=1, wall_clock_ms=100,
            correct=self._correct, timeout=False, error=None,
        )


def test_run_benchmark_runs_every_question_against_every_runner(tmp_path):
    questions = [
        Question(id="q1", repo="r", category="pinpoint", difficulty="easy",
                 question="?", expected_symbols=["x"]),
        Question(id="q2", repo="r", category="conceptual", difficulty="medium",
                 question="?", expected_symbols=["x"]),
    ]
    repos = {"r": tmp_path}
    runners = [_StubRunner("grep"), _StubRunner("repolens")]
    results = run_benchmark(questions=questions, runners=runners, repos=repos)
    assert len(results) == 4
    by_runner = {r.runner for r in results}
    assert by_runner == {"grep", "repolens"}


def test_run_benchmark_skips_questions_with_unknown_repo(tmp_path):
    questions = [
        Question(id="q1", repo="known", category="pinpoint", difficulty="easy",
                 question="?", expected_symbols=["x"]),
        Question(id="q2", repo="unknown", category="pinpoint", difficulty="easy",
                 question="?", expected_symbols=["x"]),
    ]
    repos = {"known": tmp_path}
    runners = [_StubRunner("grep")]
    results = run_benchmark(questions=questions, runners=runners, repos=repos)
    assert len(results) == 1
    assert results[0].question_id == "q1"
