"""Install/uninstall idempotent git hooks for automatic reindexing."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

HOOK_NAMES: tuple[str, ...] = ("post-commit", "post-merge", "post-checkout")

_MARKER_BEGIN = "# >>> REPOLENS_HOOK_MARKER >>>"
_MARKER_END = "# <<< REPOLENS_HOOK_MARKER <<<"


def _hook_body(python_executable: str) -> str:
    """Render the marker-bracketed hook block.

    The Python executable that performed the install is captured by absolute
    path so the hook always invokes the interpreter where repolens is
    actually importable — bare `python` on the user's PATH may point at a
    different interpreter (system Python on Windows is a common gotcha).
    Forward slashes work in POSIX shells on Windows (Git Bash/Cygwin) which
    is what git uses to run hooks.
    """
    quoted = python_executable.replace("\\", "/")
    return (
        f"{_MARKER_BEGIN}\n"
        "# Auto-installed by `repolens init`. Edit the markers to remove. Non-blocking.\n"
        f'"{quoted}" -m repolens reindex >/dev/null 2>&1 || true\n'
        f"{_MARKER_END}\n"
    )


def _hooks_dir(repo: Path) -> Path:
    git_dir = repo / ".git"
    if not git_dir.exists():
        raise RuntimeError(f"{repo} is not a git repository (no .git directory)")
    return git_dir / "hooks"


def _strip_existing_block(content: str) -> str:
    """Remove any existing REPOLENS_HOOK_MARKER block."""
    out_lines: list[str] = []
    skipping = False
    for line in content.splitlines(keepends=False):
        if line.strip() == _MARKER_BEGIN:
            skipping = True
            continue
        if skipping and line.strip() == _MARKER_END:
            skipping = False
            continue
        if skipping:
            continue
        out_lines.append(line)
    rebuilt = "\n".join(out_lines)
    if content.endswith("\n") and rebuilt and not rebuilt.endswith("\n"):
        rebuilt += "\n"
    return rebuilt


def install_hooks(repo: Path, *, python_executable: str | None = None) -> None:
    """Install (or refresh) repolens hooks. Idempotent.

    `python_executable` defaults to `sys.executable` (the interpreter currently
    running). Pass an override only for tests.
    """
    hooks = _hooks_dir(repo)
    hooks.mkdir(parents=True, exist_ok=True)
    body = _hook_body(python_executable or sys.executable)
    for name in HOOK_NAMES:
        path = hooks / name
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        cleaned = _strip_existing_block(existing) if existing else ""
        if not cleaned.strip():
            new_content = "#!/bin/sh\n" + body
        else:
            sep = "" if cleaned.endswith("\n") else "\n"
            new_content = cleaned + sep + body
        path.write_text(new_content, encoding="utf-8")
        if os.name != "nt":
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def uninstall_hooks(repo: Path) -> None:
    """Remove only the REPOLENS_HOOK_MARKER block. User content preserved."""
    hooks = _hooks_dir(repo)
    for name in HOOK_NAMES:
        path = hooks / name
        if not path.exists():
            continue
        existing = path.read_text(encoding="utf-8")
        cleaned = _strip_existing_block(existing).rstrip()
        if not cleaned or cleaned == "#!/bin/sh":
            path.unlink()
        else:
            path.write_text(cleaned + "\n", encoding="utf-8")
