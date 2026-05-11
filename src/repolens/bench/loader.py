"""Load Question records from YAML files."""
from __future__ import annotations

from pathlib import Path

import yaml

from repolens.bench.types import Question


def load_questions_from_dir(directory: Path) -> list[Question]:
    """Read every `*.yaml` under `directory` and return the merged Question list."""
    out: list[Question] = []
    if not directory.exists():
        return out
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        for entry in data:
            out.append(Question(
                id=entry["id"],
                repo=entry["repo"],
                category=entry["category"],
                difficulty=entry["difficulty"],
                question=entry["question"],
                expected_symbols=list(entry.get("expected_symbols") or []),
                expected_files=list(entry.get("expected_files") or []),
            ))
    return out
