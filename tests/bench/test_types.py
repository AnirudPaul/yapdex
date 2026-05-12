from repolens.bench.types import Question, RunResult


def test_question_required_fields():
    q = Question(
        id="q001",
        repo="click",
        category="pinpoint",
        difficulty="easy",
        question="What function parses CLI args?",
        expected_symbols=[r"parse_args"],
        expected_files=["**/core.py"],
    )
    assert q.id == "q001"
    assert q.category == "pinpoint"
    assert q.expected_symbols == [r"parse_args"]


def test_run_result_shape():
    r = RunResult(
        question_id="q001",
        runner="grep",
        repo="click",
        response="parse_args is in click/core.py",
        tokens_in=120,
        tokens_out=30,
        tool_calls=2,
        wall_clock_ms=1450,
        correct=True,
        timeout=False,
        error=None,
    )
    assert r.runner == "grep"
    assert r.correct is True
    assert r.error is None


def test_run_result_timeout_default():
    r = RunResult(
        question_id="q002", runner="repolens", repo="click",
        response="", tokens_in=0, tokens_out=0, tool_calls=0,
        wall_clock_ms=60000,
    )
    assert r.correct is False
    assert r.timeout is False
    assert r.error is None
