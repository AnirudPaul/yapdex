"""The `grep` tool wrapped for the agent loop.

Runs `git grep -n <pattern>` inside the repo so the search respects
.gitignore. Returns the first ~30 matching lines truncated to ~3KB.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from repolens.bench.agent import AgentTool


def make_grep_tool(repo_path: Path) -> AgentTool:
    def _run(args: dict) -> str:
        pattern = args.get("pattern")
        if not pattern or not isinstance(pattern, str):
            return "ERROR: missing string 'pattern' argument."
        try:
            r = subprocess.run(
                ["git", "grep", "-n", "-I", "--max-count=30", pattern],
                cwd=repo_path, capture_output=True, text=True,
                check=False, timeout=10,
            )
        except subprocess.TimeoutExpired:
            return "ERROR: grep timed out."
        out = (r.stdout or "")[:3000]
        if not out.strip():
            return "(no matches)"
        return out

    return AgentTool(
        name="grep",
        description=(
            'Search the repository with `git grep -n <pattern>`. '
            'Args: {"pattern": "<regex or literal>"}. '
            'Returns up to 30 matches, each prefixed with "file:line:".'
        ),
        run=_run,
    )
