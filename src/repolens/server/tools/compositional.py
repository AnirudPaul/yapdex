"""`compositional` — JOIN structural + L2 semantic filters."""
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
    """Filter symbols by structural + semantic criteria."""
    sql = [
        "SELECT DISTINCT s.*, f.path AS path FROM symbols s",
        "JOIN files f ON f.id = s.file_id",
    ]
    where: list[str] = []
    params: list[object] = []

    if role_tags:
        sql.append("JOIN semantic_cache sc ON sc.content_hash = s.content_hash")
        json_match_clauses = []
        for tag in role_tags:
            json_match_clauses.append(
                "EXISTS (SELECT 1 FROM json_each(sc.role_tags) WHERE value = ?)"
            )
            params.append(tag)
        where.append("(" + " OR ".join(json_match_clauses) + ")")

    if calls_pattern is not None:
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
