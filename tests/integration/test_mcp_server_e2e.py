"""End-to-end MCP protocol test: subprocess server + in-process client."""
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


def _make_indexed_repo(tiny_repo_path: Path, work: Path) -> None:
    shutil.copytree(tiny_repo_path, work)
    _git(work, "init", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "init")
    subprocess.run(
        [sys.executable, "-m", "repolens", "init", "--repo", str(work), "--no-hooks"],
        check=True, capture_output=True,
    )


@pytest.mark.integration
async def test_mcp_server_lists_seven_tools(tiny_repo_path: Path, tmp_path: Path):
    """Spin up the server, list tools, assert all seven names are present."""
    work = tmp_path / "mcp_e2e"
    _make_indexed_repo(tiny_repo_path, work)

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work)],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            expected = {
                "pinpoint", "callers", "compositional", "conceptual",
                "changes_since", "drill", "repo_overview",
            }
            assert expected.issubset(names), f"missing: {expected - names}"


@pytest.mark.integration
async def test_mcp_pinpoint_returns_authenticate(tiny_repo_path: Path, tmp_path: Path):
    work = tmp_path / "mcp_pinpoint"
    _make_indexed_repo(tiny_repo_path, work)

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "repolens", "serve", "--repo", str(work)],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("pinpoint", {"name": "authenticate"})
            # FastMCP returns structured content; the textual representation in
            # result.content[0].text contains the JSON of the dump.
            text = result.content[0].text if result.content else ""
            assert "pkg.auth.authenticate" in text
