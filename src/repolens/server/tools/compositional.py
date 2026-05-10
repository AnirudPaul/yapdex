"""`compositional` — JOIN structural filters (and role_tags placeholder for Plan 04)."""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def compositional(
    conn: sqlite3.Connection,
    *,
    role_tags: list[str] | None = None,
    calls_pattern: str | None = None,
    in_path: str | None = None,
    limit: int = 30,
) -> list[SymbolRef]:
    """Filter symbols by structural criteria.

    - `role_tags` requires the L2 semantic cache (Plan 04). In Plan 03,
      ANY non-empty `role_tags` filter returns an empty list because
      no L2 entries exist to JOIN against.
    - `calls_pattern` is a SQL LIKE pattern matched against
      `callee.qualified_name` OR `calls.callee_name` (whichever fits).
    - `in_path` is an exact repo-relative file path match.
    """
    if role_tags:
        # L2 is empty in Plan 03 — short-circuit. Plan 04 replaces this.
        return []

    sql = [
        "SELECT DISTINCT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
    ]
    where: list[str] = []
    params: list[object] = []

    if calls_pattern is not None:
        # Match against callee_qualified_name (preferred — Jedi-resolved fully
        # qualified identifier) OR callee_name (the textual identifier at the
        # call site). This lets users write "pkg.db.%" or just "get".
        sql.append(
            "JOIN calls c ON c.caller_id = s.id "
            "LEFT JOIN symbols callee_sym ON callee_sym.id = c.callee_id"
        )
        where.append("(callee_sym.qualified_name LIKE ? OR c.callee_name LIKE ?)")
        params.extend([calls_pattern, calls_pattern])
    if in_path is not None:
        where.append("f.path = ?")
        params.append(in_path)

    if where:
        sql.append("WHERE " + " AND ".join(where))
    sql.append("ORDER BY s.qualified_name LIMIT ?")
    params.append(limit)

    rows = conn.execute(" ".join(sql), params).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]
