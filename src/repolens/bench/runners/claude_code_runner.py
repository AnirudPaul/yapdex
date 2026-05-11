"""`claude-code` runner — STUB.

Claude Code requires an Anthropic API key and the official CLI. It's not
something we can run for free, so we ship a stub that errors out gracefully.
Users with an API key can subclass `ClaudeCodeRunner` and override `run()`
to call their own CLI / API wrapper.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from repolens.bench.types import Question, RunResult


class ClaudeCodeRunner:
    name: str = "claude_code"

    def __init__(self) -> None:
        pass

    def run(self, question: Question, *, repo_path: Path) -> RunResult:
        t0 = time.monotonic()
        msg = (
            "claude-code runner is a stub — subclass and override to use your "
            "Claude Code CLI or Anthropic API. Set ANTHROPIC_API_KEY to enable."
        )
        if os.environ.get("ANTHROPIC_API_KEY"):
            msg = (
                "ANTHROPIC_API_KEY detected but no claude-code integration shipped — "
                "subclass ClaudeCodeRunner.run() in your fork to add it."
            )
        return RunResult(
            question_id=question.id, runner=self.name, repo=question.repo,
            response="", tokens_in=0, tokens_out=0, tool_calls=0,
            wall_clock_ms=int((time.monotonic() - t0) * 1000),
            correct=False, timeout=False,
            error=msg,
        )
