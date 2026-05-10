"""`conceptual` — keyword-fuzzy symbol lookup via FTS5 over L1 fields.

In Plan 03 the FTS5 index is built from `symbols.name`, `qualified_name`,
and `signature`. In Plan 04 we add a richer L2-summary-backed FTS5 table
(`semantic_cache_fts`) and switch this tool to prefer it.
"""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def conceptual(
    conn: sqlite3.Connection,
    *,
    query: str,
    role_tags: list[str] | None = None,
    limit: int = 10,
) -> list[SymbolRef]:
    """Return symbols whose L1 text fields match `query` via FTS5 BM25 ranking."""
    if role_tags:
        # role_tags filter is L2-only; without it we return [] in Plan 03.
        return []

    rows = conn.execute(
        """
        SELECT s.*, f.path AS path, bm25(symbols_fts) AS rank
        FROM symbols_fts
        JOIN symbols s ON s.id = symbols_fts.rowid
        JOIN files f ON f.id = s.file_id
        WHERE symbols_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (query, limit),
    ).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]
