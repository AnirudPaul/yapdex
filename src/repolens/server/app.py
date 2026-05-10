"""FastMCP server wiring all seven repolens tools.

The server is parameterized by an open `sqlite3.Connection` and the repo root.
Tool function bodies are imported from `repolens.server.tools.*` so they stay
unit-testable without an MCP transport.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from repolens.server.tools.callers import callers as _callers
from repolens.server.tools.changes_since import changes_since as _changes_since
from repolens.server.tools.compositional import compositional as _compositional
from repolens.server.tools.conceptual import conceptual as _conceptual
from repolens.server.tools.drill import drill as _drill
from repolens.server.tools.pinpoint import pinpoint as _pinpoint
from repolens.server.tools.repo_overview import repo_overview as _repo_overview


def build_server(*, conn: sqlite3.Connection, repo_root: Path) -> FastMCP:
    """Construct a FastMCP instance with all seven tools registered."""
    server = FastMCP("repolens")

    @server.tool()
    def pinpoint(
        name: str,
        kind: Literal[
            "function", "method", "class", "async_function", "property", "module", "any",
        ] = "any",
        in_file: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Exact symbol lookup by name."""
        return [r.model_dump() for r in _pinpoint(
            conn, name=name, kind=kind, in_file=in_file, limit=limit,
        )]

    @server.tool()
    def callers(
        qualified_name: str,
        transitive: bool = False,
        limit: int = 50,
    ) -> list[dict]:
        """Find call sites for a symbol (1-hop or transitive)."""
        return [r.model_dump() for r in _callers(
            conn, qualified_name=qualified_name, transitive=transitive, limit=limit,
        )]

    @server.tool()
    def compositional(
        role_tags: list[str] | None = None,
        calls_pattern: str | None = None,
        in_path: str | None = None,
        limit: int = 30,
    ) -> list[dict]:
        """Filter symbols by structural criteria (calls_pattern + in_path)."""
        return [r.model_dump() for r in _compositional(
            conn, role_tags=role_tags, calls_pattern=calls_pattern,
            in_path=in_path, limit=limit,
        )]

    @server.tool()
    def conceptual(
        query: str,
        role_tags: list[str] | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Keyword-fuzzy symbol lookup via FTS5."""
        return [r.model_dump() for r in _conceptual(
            conn, query=query, role_tags=role_tags, limit=limit,
        )]

    @server.tool()
    def changes_since(last_commit_hash: str) -> dict:
        """Structural delta from `last_commit_hash` to HEAD."""
        return _changes_since(
            conn, repo_root=repo_root, last_commit_hash=last_commit_hash,
        ).model_dump()

    @server.tool()
    def drill(qualified_name: str, level: Literal[1, 2, 3] = 1) -> dict | None:
        """Expand a symbol at level 1 (metadata), 2 (L2 summary), or 3 (source)."""
        result = _drill(
            conn, repo_root=repo_root, qualified_name=qualified_name, level=level,
        )
        return result.model_dump() if result else None

    @server.tool()
    def repo_overview() -> dict:
        """Return a structural summary of the indexed repository."""
        return _repo_overview(conn).model_dump()

    return server
