"""`conceptual` — keyword-fuzzy symbol lookup via FTS5 over L1 fields.

In Plan 03 the FTS5 index is built from `symbols.name`, `qualified_name`,
and `signature`. In Plan 04 we add a richer L2-summary-backed FTS5 table
(`semantic_cache_fts`) and switch this tool to prefer it.
"""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def _to_fts_query(query: str) -> str:
    """Translate a natural-language query to an FTS5 expression.

    FTS5's default behavior treats multi-word queries as AND, which surprises
    users who expect fuzzy keyword search ("drift detection" returning hits
    that have either word). We split on whitespace and OR the tokens, so a
    multi-word query becomes a permissive recall-first match. BM25 still
    ranks results so symbols matching more tokens surface first.

    Tokens are wrapped in double quotes to neutralize any FTS5 operators
    that may appear in user input.
    """
    tokens = [t for t in query.split() if t]
    if not tokens:
        return ""
    quoted = [f'"{t}"' for t in tokens]
    if len(quoted) == 1:
        return quoted[0]
    return " OR ".join(quoted)


def conceptual(
    conn: sqlite3.Connection,
    *,
    query: str,
    role_tags: list[str] | None = None,
    limit: int = 10,
) -> list[SymbolRef]:
    """Return symbols whose L1 text fields match `query` via FTS5 BM25 ranking.

    Multi-word queries are OR-joined so any token can match; BM25 still
    ranks symbols containing more matching tokens higher.
    """
    if role_tags:
        # role_tags filter is L2-only; without it we return [] in Plan 03.
        return []

    fts_query = _to_fts_query(query)
    if not fts_query:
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
        (fts_query, limit),
    ).fetchall()
    return [_row_to_symbol_ref(r) for r in rows]
