"""`drill` — expand a symbol at level 1 (metadata), 2 (L2 summary), or 3 (source)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from repolens.semantic.cache import lookup_or_enqueue
from repolens.server.tools.pinpoint import _row_to_symbol_ref
from repolens.server.types import SymbolDetail


def drill(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    qualified_name: str,
    level: Literal[1, 2, 3],
) -> SymbolDetail | None:
    """Return the symbol's metadata, L2 summary (if cached), and/or raw source."""
    row = conn.execute(
        "SELECT s.*, f.path AS path FROM symbols s "
        "JOIN files f ON f.id = s.file_id "
        "WHERE s.qualified_name = ? LIMIT 1",
        (qualified_name,),
    ).fetchone()
    if row is None:
        return None
    symbol = _row_to_symbol_ref(row)

    summary: str | None = None
    source: str | None = None

    if level >= 2:
        cached = lookup_or_enqueue(conn, content_hash=row["content_hash"])
        if cached is not None:
            summary = cached["summary"]

    if level == 3:
        abs_path = repo_root / row["path"]
        try:
            file_bytes = abs_path.read_bytes()
            source = file_bytes[row["byte_start"]: row["byte_end"]].decode(
                "utf-8", errors="replace"
            )
        except OSError:
            source = None

    return SymbolDetail(symbol=symbol, level=level, summary=summary, source=source)
