"""`aider` runner — wraps the `aider-chat` CLI as a subprocess."""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path

from repolens.bench.judge import judge
from repolens.bench.types import Question, RunResult

_TOKEN_LINE = re.compile(
    r"Tokens:\s*([\d,]+)\s*sent[,.]?\s*([\d,]+)\s*received",
    re.IGNORECASE,
)


def _parse_aider_stdout_tokens(stdout: str) -> tuple[int, int]:
    m = _TOKEN_LINE.search(stdout)
    if not m:
        return (0, 0)
    return (
        int(m.group(1).replace(",", "")),
        int(m.group(2).replace(",", "")),
    )


class AiderRunner:
    name: str = "aider"

    def __init__(self, *, model: str, timeout_seconds: int = 120) -> None:
        self._model = model
        self._timeout = timeout_seconds

    def run(self, question: Question, *, repo_path: Path) -> RunResult:
        t0 = time.monotonic()
        if shutil.which("aider") is None:
            return RunResult(
                question_id=question.id, runner=self.name, repo=question.repo,
                response="", tokens_in=0, tokens_out=0, tool_calls=0,
                wall_clock_ms=0,
                correct=False, timeout=False,
                error="aider not installed; `pip install aider-chat` to enable this runner.",
            )

        try:
            r = subprocess.run(
                [
                    "aider",
                    "--model", f"ollama_chat/{self._model}",
                    "--message", question.question,
                    "--yes",
                    "--no-auto-commits",
                    "--map-tokens", "0",
                ],
                cwd=repo_path,
                capture_output=True, text=True,
                timeout=self._timeout, check=False,
            )
        except subprocess.TimeoutExpired:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return RunResult(
                question_id=question.id, runner=self.name, repo=question.repo,
                response="", tokens_in=0, tokens_out=0, tool_calls=0,
                wall_clock_ms=elapsed_ms, correct=False, timeout=True, error="aider timed out",
            )

        elapsed_ms = int((time.monotonic() - t0) * 1000)
        stdout = r.stdout or ""
        stderr = r.stderr or ""
        response = stdout + ("\n[stderr]\n" + stderr if stderr.strip() else "")
        tokens_in, tokens_out = _parse_aider_stdout_tokens(stdout)
        return RunResult(
            question_id=question.id, runner=self.name, repo=question.repo,
            response=response,
            tokens_in=tokens_in, tokens_out=tokens_out,
            tool_calls=0,
            wall_clock_ms=elapsed_ms,
            correct=judge(question, response=response),
            timeout=False,
            error=None if r.returncode == 0 else f"aider exit {r.returncode}",
        )
