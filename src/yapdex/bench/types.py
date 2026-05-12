"""Dataclasses for the bench."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Question:
    """A single hand-written benchmark question."""
    id: str
    repo: str
    category: str
    difficulty: str
    question: str
    expected_symbols: list[str] = field(default_factory=list)
    expected_files: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    """The outcome of running one question with one runner."""
    question_id: str
    runner: str
    repo: str
    response: str
    tokens_in: int
    tokens_out: int
    tool_calls: int
    wall_clock_ms: int
    correct: bool = False
    timeout: bool = False
    error: str | None = None
