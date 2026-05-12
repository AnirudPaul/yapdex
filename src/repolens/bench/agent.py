"""Shared ReAct-style agent loop used by grep_runner and repolens_runner.

The LLM sees a system prompt describing the available tools and the question.
It emits either:
  TOOL: <name> {"arg": "value", ...}     — to call a tool
  ANSWER: <free-text answer>             — to finish

We parse those, execute tool calls, append tool results back into the
conversation, and repeat until ANSWER or max_turns.

Tokens are summed across all turns from Ollama's `prompt_eval_count` and
`eval_count` fields.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

_TOOL_LINE = re.compile(r"^\s*TOOL\s*:\s*(\S+)\s+(.+)$", re.MULTILINE | re.IGNORECASE)
_ANSWER_LINE = re.compile(r"^\s*ANSWER\s*:\s*(.+)$", re.MULTILINE | re.DOTALL | re.IGNORECASE)

MAX_TOOLESS_REJECTIONS = 2


_SYSTEM_PROMPT = """\
You are answering a question about a codebase. You have access to tools listed below.

You are answering a question about a SPECIFIC codebase that you have NOT seen before.
Even if the codebase superficially resembles a project you know (e.g. a famous OSS lib),
the actual symbols, file paths, and function names in THIS repo may differ from your
training memory. Answering from memory will be WRONG.

You MUST call at least one tool before emitting ANSWER. Your FIRST response in this
conversation MUST be a TOOL: line. NEVER emit ANSWER on your first response.

To call a tool, emit exactly one line on its own:
  TOOL: <tool_name> <JSON args>

When you have the final answer, emit exactly one line on its own:
  ANSWER: <your answer — name the function/class/file you found>

CRITICAL RULES:
- Do NOT emit both a TOOL line and an ANSWER line in the same response. If you have
  enough information to answer, emit only ANSWER. If you need more information, emit
  only TOOL.
- Do not emit any prose around these lines.
- Keep ANSWER concise — just name the symbol/file. Example: `ANSWER: full_reindex in src/repolens/indexer/orchestrator.py`.

Example session:
  User: Where is the `parse_url` function defined?
  Assistant: TOOL: grep {{"pattern": "def parse_url"}}
  Tool result: src/util/urls.py:14:def parse_url(s: str) -> URL:
  Assistant: ANSWER: parse_url in src/util/urls.py

Available tools:
{tool_descriptions}
"""


@dataclass
class AgentTool:
    name: str
    description: str
    run: Callable[[dict], str]


@dataclass
class AgentResult:
    response: str
    tokens_in: int
    tokens_out: int
    tool_calls: int
    timeout: bool


def _describe(tools: list[AgentTool]) -> str:
    if not tools:
        return "  (no tools — answer from prior knowledge)"
    return "\n".join(f"  - {t.name}: {t.description}" for t in tools)


def _parse_first(text: str) -> tuple[str, str, str]:
    """Return (kind, name_or_empty, body) where kind is 'tool', 'answer', or 'noise'.

    If both an ANSWER and a TOOL line appear in the response, the ANSWER wins.
    Rationale: when the model emits both, it has enough information to answer —
    accepting the answer saves a tool roundtrip. Discovered via Plan-06 dogfood
    against qwen2.5-coder:7b, which routinely emits both.
    """
    m_ans = _ANSWER_LINE.search(text)
    if m_ans:
        return ("answer", "", m_ans.group(1).strip())
    m_tool = _TOOL_LINE.search(text)
    if m_tool:
        return ("tool", m_tool.group(1), m_tool.group(2))
    return ("noise", "", text)


def run_agent(
    client,
    *,
    model: str,
    question: str,
    tools: list[AgentTool],
    max_turns: int = 8,
) -> AgentResult:
    """Run the agent loop. Returns an AgentResult."""
    tools_by_name = {t.name: t for t in tools}
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT.format(tool_descriptions=_describe(tools))},
        {"role": "user", "content": question},
    ]
    tokens_in = 0
    tokens_out = 0
    tool_calls = 0
    tool_attempts = 0
    tooless_rejections = 0
    last_response_text = ""

    for _ in range(max_turns):
        resp = client.chat(messages=messages)
        tokens_in += int(resp.get("prompt_eval_count", 0) or 0)
        tokens_out += int(resp.get("eval_count", 0) or 0)
        content = resp.get("message", {}).get("content", "") or ""
        last_response_text = content

        kind, name, body = _parse_first(content)
        if kind == "answer":
            if tool_attempts == 0 and tooless_rejections < MAX_TOOLESS_REJECTIONS and len(tools) > 0:
                tooless_rejections += 1
                messages.append({"role": "assistant", "content": content})
                messages.append({
                    "role": "user",
                    "content": (
                        "You answered without calling any tool. The question is about a "
                        "SPECIFIC codebase you have not seen — you cannot answer from general "
                        "knowledge. Call a tool first (e.g., TOOL: <name> <args>) to inspect "
                        "the actual code, THEN emit ANSWER. Try again."
                    ),
                })
                continue
            return AgentResult(
                response=body, tokens_in=tokens_in, tokens_out=tokens_out,
                tool_calls=tool_calls, timeout=False,
            )
        if kind == "tool":
            tool_attempts += 1
            tool = tools_by_name.get(name)
            if tool is None:
                messages.append({"role": "assistant", "content": content})
                messages.append({
                    "role": "tool",
                    "content": f"ERROR: tool {name!r} is unknown. Available: {list(tools_by_name)}",
                })
                continue
            try:
                args = json.loads(body)
                if not isinstance(args, dict):
                    raise ValueError("args must be a JSON object")
            except (json.JSONDecodeError, ValueError) as e:
                messages.append({"role": "assistant", "content": content})
                messages.append({
                    "role": "tool",
                    "content": f"ERROR parsing args: {e}. Send JSON like: {{\"key\": \"value\"}}",
                })
                continue
            try:
                result = tool.run(args)
            except Exception as e:
                result = f"ERROR running {name}: {e}"
            tool_calls += 1
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "tool", "content": str(result)[:4000]})
            continue
        # Noise — re-prompt.
        messages.append({"role": "assistant", "content": content})
        messages.append({
            "role": "user",
            "content": "Please emit either a TOOL: line or an ANSWER: line.",
        })

    return AgentResult(
        response=last_response_text, tokens_in=tokens_in, tokens_out=tokens_out,
        tool_calls=tool_calls, timeout=True,
    )
