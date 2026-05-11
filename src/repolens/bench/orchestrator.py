"""Run questions x runners; emit RunResults."""
from __future__ import annotations

from pathlib import Path

from repolens.bench.runners.base import Runner
from repolens.bench.types import Question, RunResult


def run_benchmark(
    *,
    questions: list[Question],
    runners: list[Runner],
    repos: dict[str, Path],
) -> list[RunResult]:
    """For every (question, runner) pair where question.repo is in `repos`,
    call runner.run() and collect results."""
    results: list[RunResult] = []
    for q in questions:
        repo_path = repos.get(q.repo)
        if repo_path is None:
            continue
        for runner in runners:
            results.append(runner.run(q, repo_path=repo_path))
    return results
