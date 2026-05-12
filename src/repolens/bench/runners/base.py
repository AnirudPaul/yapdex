"""Runner protocol — every bench runner conforms to this shape."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from repolens.bench.types import Question, RunResult


class Runner(Protocol):
    name: str

    def run(self, question: Question, *, repo_path: Path) -> RunResult: ...
