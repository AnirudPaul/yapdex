"""Jedi-backed semantic resolution for Python: calls + qualified names."""
from __future__ import annotations

from pathlib import Path

import jedi

from repolens.parsers.base import CallEdge, Symbol


def _qualify(definition) -> str | None:
    """Best-effort fully-qualified name for a Jedi Definition/Name."""
    full = getattr(definition, "full_name", None)
    if full:
        return full
    parts: list[str] = []
    module_name = getattr(definition, "module_name", None)
    if module_name:
        parts.append(module_name)
    name = getattr(definition, "name", None)
    if name:
        parts.append(name)
    return ".".join(parts) if parts else None


def _containing_symbol(symbols: list[Symbol], offset: int) -> Symbol | None:
    """Find the smallest symbol whose [byte_start, byte_end) contains `offset`."""
    best: Symbol | None = None
    for s in symbols:
        if s.byte_start <= offset < s.byte_end:
            if best is None or (s.byte_end - s.byte_start) < (best.byte_end - best.byte_start):
                best = s
    return best


def _offset_for(source: bytes, line: int, column: int) -> int | None:
    """Convert (1-based line, 0-based column) to a byte offset, or None on failure."""
    pos = 0
    current_line = 1
    while current_line < line:
        nl = source.find(b"\n", pos)
        if nl == -1:
            return None
        pos = nl + 1
        current_line += 1
    return pos + column


def resolve_python(
    *,
    repo_root: Path,
    file_rel_path: str,
    source: bytes,
    symbols: list[Symbol],
) -> list[CallEdge]:
    """Return CallEdges for every function-call expression within any symbol body."""
    try:
        project = jedi.Project(path=str(repo_root))
        script = jedi.Script(
            code=source.decode("utf-8", errors="replace"),
            path=str(repo_root / file_rel_path),
            project=project,
        )
    except Exception:
        return []

    edges: list[CallEdge] = []
    try:
        names = script.get_names(all_scopes=True, definitions=False, references=True)
    except Exception:
        return []

    for name in names:
        if name.is_definition():
            continue
        try:
            line, col = name.line, name.column
        except Exception:
            continue
        offset = _offset_for(source, line, col)
        if offset is None:
            continue

        next_idx = offset + len(name.name)
        rest = source[next_idx: next_idx + 8]
        stripped = rest.lstrip(b" \t")
        if not stripped.startswith(b"("):
            continue

        container = _containing_symbol(symbols, offset)
        if container is None:
            continue

        callee_qname: str | None = None
        try:
            defs = name.goto(follow_imports=True, follow_builtin_imports=False)
            if defs:
                callee_qname = _qualify(defs[0])
        except Exception:
            callee_qname = None

        edges.append(CallEdge(
            caller_qname=container.qualified_name,
            callee_name=name.name,
            callee_qname=callee_qname,
            byte_start=offset,
            byte_end=next_idx,
        ))
    return edges
