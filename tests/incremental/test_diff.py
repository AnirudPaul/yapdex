from collections.abc import Callable
from pathlib import Path

from repolens.incremental.diff import diff_files_between


def test_modified_file(git_python_repo: Callable[[], Path]):
    repo = git_python_repo()
    head_initial = (repo / "main.py").read_text()
    (repo / "main.py").write_text(head_initial + "\n# touched\n")

    import subprocess
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "tweak"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("M", "main.py") in paths


def test_added_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "new_module.py").write_text("def fresh(): pass\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "add"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("A", "new_module.py") in paths


def test_deleted_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "pkg" / "db.py").unlink()
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "del"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    paths = [(e.status, e.path) for e in entries]
    assert ("D", "pkg/db.py") in paths


def test_renamed_file(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    (repo / "pkg" / "db.py").rename(repo / "pkg" / "store.py")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "rename"],
        cwd=repo, check=True, capture_output=True,
    )

    base = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()

    entries = diff_files_between(repo, base, "HEAD")
    renames = [e for e in entries if e.status == "R"]
    assert renames, f"expected at least one rename, got: {entries}"
    r = renames[0]
    assert r.old_path == "pkg/db.py"
    assert r.path == "pkg/store.py"


def test_returns_empty_when_no_changes(git_python_repo: Callable[[], Path]):
    import subprocess
    repo = git_python_repo()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    entries = diff_files_between(repo, head, "HEAD")
    assert entries == []
