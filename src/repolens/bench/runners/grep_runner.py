"""`grep` runner — Ollama agent + git grep tool. The strawman baseline."""
from __future__ import annotations

import time
from pathlib import Path

from repolens.bench.agent import run_agent
from repolens.bench.judge import judge
from repolens.bench.tools.grep_tool import make_grep_tool
from repolens.bench.types import Question, RunResult


class GrepRunner:
    name: str = "grep"

    def __init__(self, *, client, model: str, max_turns: int = 8) -> None:
        self._client = client
        self._model = model
        self._max_turns = max_turns

    def run(self, question: Question, *, repo_path: Path) -> RunResult:
        tool = make_grep_tool(repo_path)
        t0 = time.monotonic()
        try:
            ar = run_agent(
                self._client, model=self._model,
                question=question.question,
                tools=[tool],
                max_turns=self._max_turns,
            )
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return RunResult(
                question_id=question.id,
                runner=self.name,
                repo=question.repo,
                response=ar.response,
                tokens_in=ar.tokens_in,
                tokens_out=ar.tokens_out,
                tool_calls=ar.tool_calls,
                wall_clock_ms=elapsed_ms,
                correct=judge(question, response=ar.response),
                timeout=ar.timeout,
                error=None,
            )
        except Exception as e:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return RunResult(
                question_id=question.id,
                runner=self.name,
                repo=question.repo,
                response="",
                tokens_in=0, tokens_out=0, tool_calls=0,
                wall_clock_ms=elapsed_ms,
                correct=False, timeout=False, error=str(e),
            )
