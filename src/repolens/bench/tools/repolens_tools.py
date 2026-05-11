"""repolens tools wrapped for the bench agent."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from repolens.bench.agent import AgentTool
from repolens.server.tools.callers import callers
from repolens.server.tools.compositional import compositional
from repolens.server.tools.conceptual import conceptual
from repolens.server.tools.pinpoint import pinpoint
from repolens.store.connection import open_store


def _summarize_symbol(s) -> dict:
    return {
        "qualified_name": s.qualified_name,
        "kind": s.kind,
        "signature": s.signature,
        "file": s.provenance.file,
        "line": s.provenance.line_start,
    }


def make_repolens_tools(repo_path: Path) -> list[AgentTool]:
    db_path = repo_path / ".repolens" / "index.db"

    def _open() -> sqlite3.Connection:
        return open_store(db_path)

    def _pinpoint(args: dict) -> str:
        name = args.get("name")
        if not isinstance(name, str) or not name:
            return "ERROR: missing string 'name'."
        with _open() as conn:
            rows = pinpoint(conn, name=name, kind=args.get("kind", "any"),
                            in_file=args.get("in_file"), limit=args.get("limit", 20))
        return json.dumps([_summarize_symbol(r) for r in rows])[:3000]

    def _callers(args: dict) -> str:
        qn = args.get("qualified_name")
        if not isinstance(qn, str) or not qn:
            return "ERROR: missing string 'qualified_name'."
        with _open() as conn:
            sites = callers(conn, qualified_name=qn,
                            transitive=bool(args.get("transitive", False)),
                            limit=args.get("limit", 20))
        return json.dumps([
            {"caller": _summarize_symbol(s.caller), "callee_name": s.callee_name}
            for s in sites
        ])[:3000]

    def _compositional(args: dict) -> str:
        with _open() as conn:
            rows = compositional(
                conn,
                role_tags=args.get("role_tags"),
                calls_pattern=args.get("calls_pattern"),
                in_path=args.get("in_path"),
                limit=args.get("limit", 20),
            )
        return json.dumps([_summarize_symbol(r) for r in rows])[:3000]

    def _conceptual(args: dict) -> str:
        query = args.get("query")
        if not isinstance(query, str) or not query:
            return "ERROR: missing string 'query'."
        with _open() as conn:
            rows = conceptual(conn, query=query, role_tags=args.get("role_tags"),
                              limit=args.get("limit", 10))
        return json.dumps([_summarize_symbol(r) for r in rows])[:3000]

    return [
        AgentTool(
            name="pinpoint",
            description=(
                'Exact-name symbol lookup. Args: {"name": str, '
                '"kind"?: "function"|"class"|"method"|"any", "in_file"?: str}. '
                'Returns matching symbols with qualified_name, file, line.'
            ),
            run=_pinpoint,
        ),
        AgentTool(
            name="callers",
            description=(
                'Who calls this symbol? Args: {"qualified_name": str, '
                '"transitive"?: bool}. Returns list of caller symbols.'
            ),
            run=_callers,
        ),
        AgentTool(
            name="compositional",
            description=(
                'Filter symbols by structure. Args: {"role_tags"?: list[str], '
                '"calls_pattern"?: str, "in_path"?: str}. Useful for "find '
                'symbols that call X" or "find auth code".'
            ),
            run=_compositional,
        ),
        AgentTool(
            name="conceptual",
            description=(
                'Keyword-fuzzy search via FTS5 BM25. Args: {"query": str}. '
                'Best for vague "where is X handled" questions.'
            ),
            run=_conceptual,
        ),
    ]
