from repolens.bench.judge import judge
from repolens.bench.types import Question


def test_judge_matches_expected_symbol():
    q = Question(
        id="q1", repo="click", category="pinpoint", difficulty="easy",
        question="...",
        expected_symbols=[r"\bparse_args\b"],
    )
    assert judge(q, response="The function is parse_args in core.py") is True


def test_judge_rejects_missing_symbol():
    q = Question(
        id="q1", repo="click", category="pinpoint", difficulty="easy",
        question="...",
        expected_symbols=[r"\bparse_args\b"],
    )
    assert judge(q, response="I don't know") is False


def test_judge_matches_any_of_multiple_expected_symbols():
    q = Question(
        id="q1", repo="click", category="pinpoint", difficulty="easy",
        question="...",
        expected_symbols=[r"foo", r"bar"],
    )
    assert judge(q, response="The answer is bar") is True


def test_judge_file_glob_matches_path_in_response():
    q = Question(
        id="q1", repo="click", category="conceptual", difficulty="easy",
        question="...",
        expected_symbols=[],
        expected_files=["**/core.py"],
    )
    assert judge(q, response="see click/core.py line 42") is True


def test_judge_file_glob_no_match():
    q = Question(
        id="q1", repo="click", category="conceptual", difficulty="easy",
        question="...",
        expected_symbols=[],
        expected_files=["**/core.py"],
    )
    assert judge(q, response="see utils.py") is False


def test_judge_both_constraints_must_match():
    """When both expected_symbols and expected_files are set, both must match."""
    q = Question(
        id="q1", repo="click", category="compositional", difficulty="medium",
        question="...",
        expected_symbols=[r"parse_args"],
        expected_files=["**/core.py"],
    )
    assert judge(q, response="parse_args in core.py") is True
    assert judge(q, response="parse_args in utils.py") is False
    assert judge(q, response="something else in core.py") is False


def test_judge_empty_constraints_is_false_safely():
    """If no expected_symbols or expected_files were given, default to False (caller bug)."""
    q = Question(
        id="q1", repo="click", category="conceptual", difficulty="easy",
        question="...",
    )
    assert judge(q, response="anything") is False
