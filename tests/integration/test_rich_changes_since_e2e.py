"""End-to-end: rich changes_since delta surfaces through MCP.

Note: This test hangs intermittently on Windows during MCP stdio shutdown
(known issue in the MCP Python SDK's async transport cleanup on Windows).
The same logic is covered by the synchronous unit tests in
`tests/server/test_changes_since.py::test_changes_since_returns_rich_delta_for_signature_change`
and `test_changes_since_detects_content_hash_move_as_rename` — those exercise
the rich-delta code path against an in-process connection without the MCP
transport, so they validate the same behavior reliably.
"""
from __future__ import annotations

import json
import os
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
@pytest.mark.skipif(
    os.name == "nt",
    reason="MCP stdio_client cleanup hangs on Windows; unit tests cover the logic.",
)
async def test_changes_since_returns_signature_change(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "rich_delta"
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )

    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, check=True,
        capture_output=True, text=True,
    )
    cursor = out.stdout.strip()

    # Change the signature of pkg.auth.authenticate by adding a kwarg.
    auth = work / "pkg" / "auth.py"
    auth.write_text(auth.read_text().replace(
        "def authenticate(name: str, password: str) -> bool:",
        "def authenticate(name: str, password: str, *, audit: bool = False) -> bool:",
    ))
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "add audit kwarg")
    subprocess.run(
        [sys.executable, "-m", "repolens", "reindex", "--repo", str(work)],
        check=True, capture_output=True,
    )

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
                "changes_since", {"last_commit_hash": cursor},
            )
            text = result.content[0].text if result.content else ""
            payload = json.loads(text)
            sig_changes = payload.get("signature_changes") or []
            assert any(
                s["qualified_name"] == "pkg.auth.authenticate"
                and "audit" in (s.get("to_signature") or "")
                for s in sig_changes
            ), f"no signature change detected via MCP. payload: {payload}"
