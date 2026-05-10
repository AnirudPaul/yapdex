"""Walk a repo, yielding (path, language) for indexable files."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pathspec

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
}

ALWAYS_SKIP_DIRS: frozenset[str] = frozenset(
    {".git", ".repolens", "__pycache__", "node_modules", ".venv", "venv", ".tox", ".mypy_cache",
     ".pytest_cache", ".ruff_cache", "dist", "build"}
)


def _load_ignore_spec(repo: Path) -> pathspec.PathSpec:
    patterns: list[str] = []
    for fname in (".gitignore", ".repolensignore"):
        f = repo / fname
        if f.exists():
            patterns.extend(f.read_text(encoding="utf-8", errors="replace").splitlines())
    return pathspec.PathSpec.from_lines("gitwildmatch", patterns)


def walk_repo(repo: Path) -> Iterator[tuple[Path, str]]:
    """Yield (absolute_path, language) for every indexable file under `repo`."""
    spec = _load_ignore_spec(repo)

    def _walk(current: Path) -> Iterator[tuple[Path, str]]:
        for entry in sorted(current.iterdir()):
            if entry.is_dir():
                if entry.name in ALWAYS_SKIP_DIRS:
                    continue
                rel = entry.relative_to(repo).as_posix() + "/"
                if spec.match_file(rel):
                    continue
                yield from _walk(entry)
            elif entry.is_file():
                rel = entry.relative_to(repo).as_posix()
                if spec.match_file(rel):
                    continue
                lang = EXTENSION_TO_LANGUAGE.get(entry.suffix.lower())
                if lang is None:
                    continue
                yield entry, lang

    yield from _walk(repo)
