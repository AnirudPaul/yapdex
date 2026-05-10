from pathlib import Path

from repolens.walker.walker import walk_repo


def _make(repo: Path, rel: str, content: str = "") -> Path:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def test_yields_python_files(tmp_path: Path):
    _make(tmp_path, "a.py", "x = 1")
    _make(tmp_path, "pkg/b.py", "y = 2")

    found = sorted((str(p.relative_to(tmp_path)).replace("\\", "/"), lang)
                   for p, lang in walk_repo(tmp_path))
    assert found == [("a.py", "python"), ("pkg/b.py", "python")]


def test_skips_unsupported_extensions(tmp_path: Path):
    _make(tmp_path, "a.py", "")
    _make(tmp_path, "README.md", "")
    _make(tmp_path, "img.png", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["a.py"]


def test_always_skips_dot_git(tmp_path: Path):
    _make(tmp_path, ".git/config", "")
    _make(tmp_path, ".git/objects/aa/bb.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_always_skips_pycache_and_venv(tmp_path: Path):
    _make(tmp_path, "__pycache__/junk.py", "")
    _make(tmp_path, ".venv/lib/x.py", "")
    _make(tmp_path, "node_modules/pkg/index.js", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_respects_gitignore(tmp_path: Path):
    _make(tmp_path, ".gitignore", "secret/\n*.tmp.py\n")
    _make(tmp_path, "secret/hidden.py", "")
    _make(tmp_path, "scratch.tmp.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_respects_repolensignore(tmp_path: Path):
    _make(tmp_path, ".repolensignore", "ignored.py\n")
    _make(tmp_path, "ignored.py", "")
    _make(tmp_path, "real.py", "")

    paths = [str(p.relative_to(tmp_path)).replace("\\", "/") for p, _ in walk_repo(tmp_path)]
    assert paths == ["real.py"]


def test_detects_multiple_languages(tmp_path: Path):
    _make(tmp_path, "a.py", "")
    _make(tmp_path, "b.ts", "")
    _make(tmp_path, "c.go", "")

    found = sorted({lang for _, lang in walk_repo(tmp_path)})
    assert found == ["go", "python", "typescript"]
