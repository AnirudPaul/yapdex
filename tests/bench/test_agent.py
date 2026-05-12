import re
from unittest.mock import MagicMock

import pytest  # noqa: F401

from repolens.bench.agent import (
    _ANSWER_LINE,
    _SYSTEM_PROMPT,
    _TOOL_LINE,
    AgentResult,
    AgentTool,
    _parse_first,
    run_agent,
)


def _mock_client(responses: list[str]):
    """Build a mocked OllamaClient.chat() that yields the given responses in order."""
    client = MagicMock()
    seen = {"i": 0}

    def chat(messages):
        i = seen["i"]
        seen["i"] += 1
        return {
            "message": {"content": responses[i]},
            "prompt_eval_count": 100,
            "eval_count": 20,
        }
    client.chat.side_effect = chat
    return client


def test_run_agent_answers_directly_no_tools():
    client = _mock_client(["ANSWER: it's 42"])
    res = run_agent(
        client, model="qwen2.5:7b",
        question="What is the answer?",
        tools=[],
        max_turns=5,
    )
    assert isinstance(res, AgentResult)
    assert res.response == "it's 42"
    assert res.tool_calls == 0
    assert res.tokens_in == 100
    assert res.tokens_out == 20
    assert res.timeout is False


def test_run_agent_uses_one_tool_then_answers():
    tool = AgentTool(
        name="grep",
        description="Search for a string in files.",
        run=lambda args: f"found in main.py: {args['pattern']}",
    )
    client = _mock_client([
        'TOOL: grep {"pattern": "foo"}',
        "ANSWER: foo is in main.py",
    ])
    res = run_agent(
        client, model="qwen2.5:7b",
        question="Where is foo?",
        tools=[tool],
        max_turns=5,
    )
    assert res.response == "foo is in main.py"
    assert res.tool_calls == 1
    assert res.tokens_in == 200
    assert res.tokens_out == 40


def test_run_agent_handles_unknown_tool_name():
    tool = AgentTool(name="grep", description="X", run=lambda args: "ok")
    client = _mock_client([
        'TOOL: nonexistent {}',
        "ANSWER: i couldn't",
    ])
    res = run_agent(
        client, model="qwen2.5:7b",
        question="?", tools=[tool], max_turns=5,
    )
    assert res.tool_calls == 0
    assert "couldn't" in res.response.lower()


def test_run_agent_handles_malformed_tool_args():
    tool = AgentTool(name="grep", description="X", run=lambda args: "ok")
    client = _mock_client([
        'TOOL: grep not-json',
        "ANSWER: done",
    ])
    res = run_agent(
        client, model="qwen2.5:7b",
        question="?", tools=[tool], max_turns=5,
    )
    assert res.tool_calls == 0


def test_run_agent_times_out():
    """If the LLM loops without ANSWER, we cap at max_turns and mark timeout."""
    tool = AgentTool(name="grep", description="X", run=lambda args: "ok")
    client = _mock_client([
        'TOOL: grep {"pattern": "x"}',
        'TOOL: grep {"pattern": "y"}',
        'TOOL: grep {"pattern": "z"}',
    ])
    res = run_agent(
        client, model="qwen2.5:7b",
        question="?", tools=[tool], max_turns=3,
    )
    assert res.timeout is True
    assert res.tool_calls == 3


def test_parse_first_recognizes_lowercase_answer():
    """qwen2.5-coder:7b writes 'Answer:' — must be recognized as terminal."""
    kind, _name, body = _parse_first("Answer: hello world")
    assert kind == "answer"
    assert body == "hello world"


def test_parse_first_recognizes_mixed_case_tool():
    """Models sometimes lowercase 'tool'. Accept it."""
    kind, name, body = _parse_first('tool: grep {"pattern": "foo"}')
    assert kind == "tool"
    assert name == "grep"
    assert '"pattern": "foo"' in body


def test_answer_regex_has_ignorecase_flag():
    """Regression guard: ensure the flag stays set."""
    assert _ANSWER_LINE.flags & re.IGNORECASE
    assert _TOOL_LINE.flags & re.IGNORECASE


def test_parse_first_prefers_answer_when_both_appear():
    """When the model emits both TOOL and ANSWER, accept the answer.
    Plan-06 dogfood showed qwen2.5-coder:7b doing this regularly.
    """
    text = (
        'TOOL: conceptual {"query": "delta"}\n'
        '\n'
        'Answer: compute_delta\n'
    )
    kind, _name, body = _parse_first(text)
    assert kind == "answer"
    assert body.strip() == "compute_delta"


def test_parse_first_tool_only_still_works():
    """Regression: a TOOL-only response must still be detected as a tool call."""
    kind, name, _body = _parse_first('TOOL: grep {"pattern": "echo"}')
    assert kind == "tool"
    assert name == "grep"


def test_parse_first_answer_only_still_works():
    """Regression: an ANSWER-only response is terminal."""
    kind, _name, body = _parse_first("ANSWER: hello")
    assert kind == "answer"
    assert body == "hello"


def test_system_prompt_requires_tool_use_when_tools_available():
    """The prompt must explicitly require at least one tool call,
    and forbid emitting both ANSWER and TOOL in the same response.
    """
    rendered = _SYSTEM_PROMPT.format(tool_descriptions="  - grep: ...")
    assert "MUST call" in rendered or "must call at least one" in rendered.lower()
    assert "do not also emit" in rendered.lower() or "do not emit both" in rendered.lower()
    assert "TOOL:" in rendered
    assert "ANSWER:" in rendered
