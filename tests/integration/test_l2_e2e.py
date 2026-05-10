"""End-to-end: seeded L2 entry surfaces through MCP drill tool."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )


@pytest.mark.integration
async def test_drill_level_2_returns_seeded_l2_summary_via_mcp(
    tiny_repo_path: Path, tmp_path: Path,
):
    work = tmp_path / "l2_e2e"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    # Seed L2 directly for the authenticate symbol.
    from repolens.store.connection import open_store
    from repolens.store.writes import upsert_semantic_cache
    conn = open_store(work / ".repolens" / "index.db")
    try:
        ch = conn.execute(
            "SELECT content_hash FROM symbols WHERE qualified_name='pkg.auth.authenticate'"
        ).fetchone()["content_hash"]
        upsert_semantic_cache(
            conn, content_hash=ch,
            summary="The auth gateway. Validates credentials.",
            role_tags=["auth", "validator"], side_effects=["db_read"],
            confidence=0.92, generated_at=1, generator_model="ollama:qwen2.5:7b",
        )
        conn.execute("INSERT INTO semantic_cache_fts(semantic_cache_fts) VALUES('rebuild')")
        conn.commit()
    finally:
        conn.close()

    # Talk to the server via MCP. Use --no-l2 so the worker doesn't try to
    # contact a (nonexistent) Ollama in CI.
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work), "--no-l2"],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "drill",
                {"qualified_name": "pkg.auth.authenticate", "level": 2},
            )
            text = result.content[0].text if result.content else ""
            assert "The auth gateway" in text or "Validates credentials" in text
