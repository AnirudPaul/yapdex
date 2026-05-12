"""Clone external bench repos at frozen SHAs.

Re-run anytime; it's idempotent. The repos go to `benchmarks/repos/<name>/`
which is gitignored.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Frozen external test repos. Pinning to a specific commit guarantees the
# benchmark's questions stay valid regardless of upstream churn.
REPOS = {
    "click": {
        "url": "https://github.com/pallets/click.git",
        # click v8.1.7 tag — small, stable, well-documented.
        # Verified via `git rev-list -n 1 8.1.7` against pallets/click.
        "sha": "874ca2bc1c30d93a4ac6e36a15ed685eafe89097",
    },
}

ROOT = Path(__file__).parent / "repos"


def _is_at_sha(repo_dir: Path, sha: str) -> bool:
    if not (repo_dir / ".git").exists():
        return False
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo_dir,
            check=True, capture_output=True, text=True,
        )
        return r.stdout.strip().startswith(sha[:12])
    except subprocess.CalledProcessError:
        return False


def _clone_at_sha(name: str, url: str, sha: str) -> None:
    target = ROOT / name
    if _is_at_sha(target, sha):
        print(f"[ok] {name} already at {sha[:12]}")
        return
    if target.exists():
        print(f"[clean] removing stale {target}")
        # Use git to remove (handles read-only files on Windows).
        subprocess.run(
            [sys.executable, "-c",
             "import shutil, sys, stat, os;"
             "p=sys.argv[1];"
             "shutil.rmtree(p, onerror=lambda f,p,e: (os.chmod(p,stat.S_IWRITE), f(p)))",
             str(target)],
            check=True,
        )
    target.mkdir(parents=True, exist_ok=True)
    print(f"[clone] {name} <- {url}")
    subprocess.run(["git", "clone", url, str(target)], check=True)
    print(f"[checkout] {name} -> {sha[:12]}")
    subprocess.run(["git", "checkout", sha], cwd=target, check=True)


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, info in REPOS.items():
        _clone_at_sha(name, info["url"], info["sha"])


if __name__ == "__main__":
    main()
