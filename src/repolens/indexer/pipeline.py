"""Per-file indexing: read source, parse, resolve."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from repolens.parsers.base import ParseResult
from repolens.parsers.generic_parser import parse_generic
from repolens.parsers.python_parser import parse_python
from repolens.resolver.jedi_resolver import resolve_python

# Top-level directories that are packaging-layout conventions, not part of the
# actual Python import path. Stripped from qualified_name so cross-file
# resolution matches Jedi's `full_name` (which uses the import path, not the
# filesystem path).
_PACKAGING_LAYOUT_PREFIXES: tuple[str, ...] = ("src", "lib")


def _module_dotted_for_python(rel_path: str) -> str:
    no_ext = rel_path[:-3] if rel_path.endswith(".py") else rel_path
    parts = no_ext.split("/")
    if parts and parts[0] in _PACKAGING_LAYOUT_PREFIXES:
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__main__"


def index_one_file(
    *,
    repo_root: Path,
    abs_path: Path,
    language: str,
) -> ParseResult:
    rel = abs_path.relative_to(repo_root).as_posix()
    try:
        source = abs_path.read_bytes()
    except OSError as e:
        return ParseResult(path=rel, language=language, error=f"read failed: {e}")

    if language == "python":
        result = parse_python(rel, source, module_dotted=_module_dotted_for_python(rel))
        if result.error is None and result.symbols:
            calls = resolve_python(
                repo_root=repo_root,
                file_rel_path=rel,
                source=source,
                symbols=result.symbols,
            )
            return replace(result, calls=calls)
        return result
    return parse_generic(rel, source, language=language)
