"""Regex/file-glob correctness checker for bench responses."""
from __future__ import annotations

import fnmatch
import re

from repolens.bench.types import Question


def judge(question: Question, response: str) -> bool:
    """Return True iff `response` satisfies the question's expectations.

    - If `expected_symbols` is non-empty, at least ONE regex must match.
    - If `expected_files` is non-empty, at least ONE glob must match SOME
      path-shaped token in `response` (split on whitespace and punctuation).
    - If BOTH constraints are present, BOTH must match.
    - If NEITHER is present, return False (caller likely forgot to fill the
      question — better to fail loudly).
    """
    if not question.expected_symbols and not question.expected_files:
        return False

    if question.expected_symbols:
        if not any(re.search(p, response) for p in question.expected_symbols):
            return False

    if question.expected_files:
        path_tokens = re.findall(r"[\w/\\.-]+\.\w+", response)
        for pattern in question.expected_files:
            for token in path_tokens:
                if pattern.startswith("**/"):
                    suffix = pattern[3:]
                    if fnmatch.fnmatch(token, suffix) or token.endswith(suffix):
                        return True
                elif fnmatch.fnmatch(token, pattern):
                    return True
        return False

    return True
