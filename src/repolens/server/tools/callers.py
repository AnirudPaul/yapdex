"""`callers` — who calls this symbol? L1 only."""
from __future__ import annotations

import sqlite3

from repolens.server.types import CallSite, Provenance, SymbolRef

__all__ = ["callers"]


def callers(
    conn: sqlite3.Connection,
    *,
    qualified_name: str,
    transitive: bool = False,
    limit: int = 50,
) -> list[CallSite]:
    """Return CallSite records for everything calling `qualified_name`.

    1-hop by default; with `transitive=True` walks the inverse call graph
    via a recursive CTE (capped by `limit` to bound runtime on cycles).
    """
    if transitive:
        return _transitive_callers(conn, qualified_name, limit)
    return _direct_callers(conn, qualified_name, limit)


def _direct_callers(
    conn: sqlite3.Connection, qualified_name: str, limit: int,
) -> list[CallSite]:
    rows = conn.execute(
        """
        SELECT
            c.callee_name AS callee_name,
            callee.qualified_name AS callee_qualified_name,
            c.byte_start AS call_byte_start,
            c.byte_end AS call_byte_end,
            caller.id AS caller_id, caller.name AS caller_name,
            caller.qualified_name AS caller_qualified_name,
            caller.kind AS caller_kind,
            caller.signature AS caller_signature,
            caller.byte_start AS caller_byte_start,
            caller.byte_end AS caller_byte_end,
            caller.line_start AS caller_line_start,
            caller.line_end AS caller_line_end,
            caller.content_hash AS caller_content_hash,
            caller.commit_hash AS caller_commit_hash,
            caller.is_public AS caller_is_public,
            caller.resolution AS caller_resolution,
            caller_file.path AS caller_path
        FROM symbols callee
        JOIN calls c ON c.callee_id = callee.id
        JOIN symbols caller ON caller.id = c.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        WHERE callee.qualified_name = ?
        ORDER BY caller.qualified_name
        LIMIT ?
        """,
        (qualified_name, limit),
    ).fetchall()
    return [_row_to_callsite(r) for r in rows]


def _transitive_callers(
    conn: sqlite3.Connection, qualified_name: str, limit: int,
) -> list[CallSite]:
    rows = conn.execute(
        """
        WITH RECURSIVE upstream(caller_id, callee_name, callee_qualified_name,
                                call_byte_start, call_byte_end, depth) AS (
            SELECT c.caller_id,
                   c.callee_name,
                   callee.qualified_name,
                   c.byte_start, c.byte_end,
                   1
            FROM symbols callee
            JOIN calls c ON c.callee_id = callee.id
            WHERE callee.qualified_name = ?
            UNION
            SELECT c.caller_id,
                   c.callee_name,
                   parent.qualified_name,
                   c.byte_start, c.byte_end,
                   u.depth + 1
            FROM upstream u
            JOIN symbols parent ON parent.id = u.caller_id
            JOIN calls c ON c.callee_id = parent.id
            WHERE u.depth < 50
        )
        SELECT DISTINCT
            u.callee_name AS callee_name,
            u.callee_qualified_name AS callee_qualified_name,
            u.call_byte_start AS call_byte_start,
            u.call_byte_end AS call_byte_end,
            caller.id AS caller_id, caller.name AS caller_name,
            caller.qualified_name AS caller_qualified_name,
            caller.kind AS caller_kind,
            caller.signature AS caller_signature,
            caller.byte_start AS caller_byte_start,
            caller.byte_end AS caller_byte_end,
            caller.line_start AS caller_line_start,
            caller.line_end AS caller_line_end,
            caller.content_hash AS caller_content_hash,
            caller.commit_hash AS caller_commit_hash,
            caller.is_public AS caller_is_public,
            caller.resolution AS caller_resolution,
            caller_file.path AS caller_path
        FROM upstream u
        JOIN symbols caller ON caller.id = u.caller_id
        JOIN files caller_file ON caller_file.id = caller.file_id
        ORDER BY caller.qualified_name
        LIMIT ?
        """,
        (qualified_name, limit),
    ).fetchall()
    return [_row_to_callsite(r) for r in rows]


def _row_to_callsite(row) -> CallSite:
    """Materialize the caller SymbolRef from the prefixed columns."""
    caller = SymbolRef(
        name=row["caller_name"],
        qualified_name=row["caller_qualified_name"],
        kind=row["caller_kind"],
        signature=row["caller_signature"],
        is_public=bool(row["caller_is_public"]),
        resolution=row["caller_resolution"],
        provenance=Provenance(
            file=row["caller_path"],
            byte_start=row["caller_byte_start"],
            byte_end=row["caller_byte_end"],
            line_start=row["caller_line_start"],
            line_end=row["caller_line_end"],
            content_hash=row["caller_content_hash"],
            commit_hash=row["caller_commit_hash"],
        ),
    )
    return CallSite(
        caller=caller,
        callee_name=row["callee_name"],
        callee_qualified_name=row["callee_qualified_name"],
        line=caller.provenance.line_start,
        byte_start=row["call_byte_start"],
        byte_end=row["call_byte_end"],
    )
