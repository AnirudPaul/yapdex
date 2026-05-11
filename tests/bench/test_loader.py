from pathlib import Path

from repolens.bench.loader import load_questions_from_dir


def test_load_questions_from_dir(tmp_path: Path):
    yaml_dir = tmp_path / "questions"
    yaml_dir.mkdir()
    (yaml_dir / "a.yaml").write_text("""\
- id: q001
  repo: click
  category: pinpoint
  difficulty: easy
  question: Where is parse_args?
  expected_symbols:
    - parse_args
  expected_files:
    - "**/core.py"
""")
    (yaml_dir / "b.yaml").write_text("""\
- id: q002
  repo: repolens_self
  category: conceptual
  difficulty: medium
  question: Where is rate limiting?
  expected_symbols:
    - rate_limit
""")
    qs = load_questions_from_dir(yaml_dir)
    by_id = {q.id: q for q in qs}
    assert "q001" in by_id and "q002" in by_id
    assert by_id["q001"].category == "pinpoint"
    assert by_id["q001"].expected_files == ["**/core.py"]
    assert by_id["q002"].expected_files == []


def test_load_questions_from_empty_dir(tmp_path: Path):
    (tmp_path / "empty").mkdir()
    qs = load_questions_from_dir(tmp_path / "empty")
    assert qs == []
