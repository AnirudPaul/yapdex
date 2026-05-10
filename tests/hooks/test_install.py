import os
import stat
import subprocess
from pathlib import Path

import pytest

from repolens.hooks.install import (
    HOOK_NAMES,
    install_hooks,
    uninstall_hooks,
)


def _git_init(target: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True, capture_output=True)


def test_install_creates_each_hook(tmp_path: Path):
    _git_init(tmp_path)
    install_hooks(tmp_path)
    for name in HOOK_NAMES:
        p = tmp_path / ".git" / "hooks" / name
        assert p.exists(), f"hook missing: {name}"
        body = p.read_text()
        assert "REPOLENS_HOOK_MARKER" in body
        assert "repolens" in body


def test_install_is_idempotent(tmp_path: Path):
    _git_init(tmp_path)
    install_hooks(tmp_path)
    body_first = (tmp_path / ".git" / "hooks" / "post-commit").read_text()
    install_hooks(tmp_path)
    body_second = (tmp_path / ".git" / "hooks" / "post-commit").read_text()
    assert body_first == body_second


def test_install_preserves_existing_user_hook(tmp_path: Path):
    _git_init(tmp_path)
    p = tmp_path / ".git" / "hooks" / "post-commit"
    p.write_text("#!/bin/sh\necho 'user hook ran'\n")
    if os.name != "nt":
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    install_hooks(tmp_path)
    body = p.read_text()
    assert "echo 'user hook ran'" in body
    assert "REPOLENS_HOOK_MARKER" in body


def test_uninstall_removes_only_our_block(tmp_path: Path):
    _git_init(tmp_path)
    p = tmp_path / ".git" / "hooks" / "post-commit"
    p.write_text("#!/bin/sh\necho 'user hook ran'\n")
    install_hooks(tmp_path)
    uninstall_hooks(tmp_path)
    body = p.read_text()
    assert "echo 'user hook ran'" in body
    assert "REPOLENS_HOOK_MARKER" not in body


def test_install_errors_on_non_git_dir(tmp_path: Path):
    with pytest.raises(RuntimeError):
        install_hooks(tmp_path)


def test_install_uses_absolute_python_path(tmp_path: Path):
    """The hook must reference an absolute Python path, not bare `python`.

    Hooks run with whatever PATH git inherits; bare `python` may resolve to
    a different interpreter (system Python on Windows is the common case)
    where repolens isn't importable. The hook silently fails in that case
    (`|| true`), which is exactly the bug Plan-02 dogfooding caught.
    """
    _git_init(tmp_path)
    install_hooks(tmp_path, python_executable="/custom/path/to/python")
    body = (tmp_path / ".git" / "hooks" / "post-commit").read_text()
    assert '"/custom/path/to/python" -m repolens reindex' in body
