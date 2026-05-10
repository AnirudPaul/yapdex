"""`conceptual` — keyword-fuzzy symbol lookup.

Plan 04: queries L2 (`semantic_cache_fts` over LLM-generated summaries) AND L1
(`symbols_fts` over name/qualified_name/signature). L2 hits are ranked higher
because they reflect actual semantic content.
"""
from __future__ import annotations

import sqlite3

from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolRef


def _to_fts_query(query: str) -> str:
    """Translate a natural-language query to an FTS5 expression (OR-joined tokens)."""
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
    """Return symbols matching `query`, preferring L2 summary hits over L1."""
    fts_query = _to_fts_query(query)
    if not fts_query:
        return []

    l2_rows = conn.execute(
        """
        SELECT s.*, f.path AS path, bm25(semantic_cache_fts) AS rank
        FROM semantic_cache_fts
        JOIN semantic_cache sc ON sc.rowid = semantic_cache_fts.rowid
        JOIN symbols s ON s.content_hash = sc.content_hash
        JOIN files f ON f.id = s.file_id
        WHERE semantic_cache_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()

    seen_ids: set[int] = {r["id"] for r in l2_rows}
    results: list[SymbolRef] = [_row_to_symbol_ref(r) for r in l2_rows]

    remaining = limit - len(results)
    if remaining > 0:
        l1_rows = conn.execute(
            """
            SELECT s.*, f.path AS path, bm25(symbols_fts) AS rank
            FROM symbols_fts
            JOIN symbols s ON s.id = symbols_fts.rowid
            JOIN files f ON f.id = s.file_id
            WHERE symbols_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (fts_query, remaining + len(seen_ids)),
        ).fetchall()
        for r in l1_rows:
            if r["id"] in seen_ids:
                continue
            results.append(_row_to_symbol_ref(r))
            seen_ids.add(r["id"])
            if len(results) >= limit:
                break

    if role_tags:
        if not results:
            return []
        ids = [r.qualified_name for r in results]
        placeholders = ",".join("?" * len(ids))
        tag_placeholders = ",".join("?" * len(role_tags))
        keep_qnames = {
            r["qualified_name"]
            for r in conn.execute(
                f"""
                SELECT s.qualified_name FROM symbols s
                JOIN semantic_cache sc ON sc.content_hash = s.content_hash
                WHERE s.qualified_name IN ({placeholders})
                  AND EXISTS (
                    SELECT 1 FROM json_each(sc.role_tags)
                    WHERE value IN ({tag_placeholders})
                  )
                """,
                ids + role_tags,
            ).fetchall()
        }
        results = [r for r in results if r.qualified_name in keep_qnames]

    return results[:limit]
