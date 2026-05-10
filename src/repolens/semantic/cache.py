"""L2 cache read API + lazy enqueue helper."""
from __future__ import annotations

import json
import sqlite3
import time

from repolens.store.writes import enqueue_l2


def _row_to_entry(row) -> dict:
    return {
        "summary": row["summary"],
        "role_tags": json.loads(row["role_tags"]) if row["role_tags"] else [],
        "side_effects": json.loads(row["side_effects"]) if row["side_effects"] else [],
        "confidence": float(row["confidence"]),
        "generated_at": int(row["generated_at"]),
        "generator_model": row["generator_model"],
    }


def get_cached(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
) -> dict | None:
    row = conn.execute(
        "SELECT * FROM semantic_cache WHERE content_hash = ?",
        (content_hash,),
    ).fetchone()
    return _row_to_entry(row) if row else None


def lookup_or_enqueue(
    conn: sqlite3.Connection,
    *,
    content_hash: str,
) -> dict | None:
    """Return cached entry or None. On None, enqueue for the worker."""
    entry = get_cached(conn, content_hash=content_hash)
    if entry is not None:
        return entry
    enqueue_l2(conn, content_hash=content_hash, enqueued_at=int(time.time()))
    conn.commit()
    return None


def lookup_many_or_enqueue(
    conn: sqlite3.Connection,
    *,
    content_hashes: list[str],
) -> dict[str, dict]:
    """Return {content_hash → entry} for cache hits. Misses are enqueued."""
    if not content_hashes:
        return {}
    placeholders = ",".join("?" * len(content_hashes))
    rows = conn.execute(
        f"SELECT * FROM semantic_cache WHERE content_hash IN ({placeholders})",
        content_hashes,
    ).fetchall()
    found = {r["content_hash"]: _row_to_entry(r) for r in rows}

    missing = [ch for ch in content_hashes if ch not in found]
    now = int(time.time())
    for ch in missing:
        enqueue_l2(conn, content_hash=ch, enqueued_at=now)
    if missing:
        conn.commit()
    return found
