"""Generate an L2 cache entry for a single symbol."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from repolens.semantic.ollama import OllamaClient
from repolens.semantic.prompt import PromptInputs, build_prompt, parse_response
from repolens.store.writes import mark_l2_done, upsert_semantic_cache


def generate_for_symbol(
    conn: sqlite3.Connection,
    client: OllamaClient,
    *,
    content_hash: str,
    repo_root: Path,
) -> bool:
    """Generate an L2 entry for the symbol identified by `content_hash`.

    Returns False if the content_hash isn't in the symbols table (already
    deleted or never indexed). Raises OllamaError on transport failure or
    ValueError on malformed LLM output — caller should `mark_l2_failed`.
    """
    row = conn.execute(
        """
        SELECT s.qualified_name, s.kind, s.signature,
               s.byte_start, s.byte_end, f.path AS path
        FROM symbols s
        JOIN files f ON f.id = s.file_id
        WHERE s.content_hash = ?
        LIMIT 1
        """,
        (content_hash,),
    ).fetchone()
    if row is None:
        return False

    body_text: str | None = None
    abs_path = repo_root / row["path"]
    if abs_path.exists():
        try:
            file_bytes = abs_path.read_bytes()
            slice_bytes = file_bytes[row["byte_start"]: row["byte_end"]]
            body_text = slice_bytes.decode("utf-8", errors="replace")
        except OSError:
            body_text = None

    prompt = build_prompt(PromptInputs(
        qualified_name=row["qualified_name"],
        kind=row["kind"],
        signature=row["signature"],
        body_text=body_text,
        file_path=row["path"],
    ))
    raw = client.generate_json(prompt)
    parsed = parse_response(raw)

    upsert_semantic_cache(
        conn,
        content_hash=content_hash,
        summary=parsed.summary,
        role_tags=parsed.role_tags,
        side_effects=parsed.side_effects,
        confidence=parsed.confidence,
        generated_at=int(time.time()),
        generator_model=f"ollama:{getattr(client, '_model', 'unknown')}",
    )
    conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
    mark_l2_done(conn, content_hash=content_hash)
    conn.commit()
    return True
