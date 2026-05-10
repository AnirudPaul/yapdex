"""`pinpoint` — exact symbol lookup. L1 only."""
from __future__ import annotations

import sqlite3
from typing import Literal

from repolens.server.types import Provenance, SymbolRef


def pinpoint(
    conn: sqlite3.Connection,
    *,
    name: str,
    kind: Literal["function", "method", "class", "async_function", "property", "module", "any"] = "any",
    in_file: str | None = None,
    limit: int = 50,
) -> list[SymbolRef]:
    """Return symbols whose `name` exactly matches.

    Multiple matches are possible (same `name` in different files / containers).
    `kind="any"` (default) matches every symbol kind. `in_file` constrains to a
    single repo-relative path.
    """
    sql = [
        "SELECT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
        "WHERE s.name = ?",
    ]
    params: list[object] = [name]
    if kind != "any":
        sql.append("AND s.kind = ?")
        params.append(kind)
    if in_file is not None:
        sql.append("AND f.path = ?")
        params.append(in_file)
    sql.append("ORDER BY s.qualified_name LIMIT ?")
    params.append(limit)

    rows = conn.execute(" ".join(sql), params).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]


def _row_to_symbol_ref(row) -> SymbolRef:
    return SymbolRef(
        name=row["name"],
        qualified_name=row["qualified_name"],
        kind=row["kind"],
        signature=row["signature"],
        is_public=bool(row["is_public"]),
        resolution=row["resolution"],
        provenance=Provenance(
            file=row["path"],
            byte_start=row["byte_start"],
            byte_end=row["byte_end"],
            line_start=row["line_start"],
            line_end=row["line_end"],
            content_hash=row["content_hash"],
            commit_hash=row["commit_hash"],
        ),
    )
