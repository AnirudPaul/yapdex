"""`repo_overview` — cold-start structural + semantic summary."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

from repolens.server.types import RepoOverview

_FRAMEWORK_SIGNAL_TAGS: frozenset[str] = frozenset({
    "http_handler", "route_handler", "middleware",
    "cli_command", "scheduler", "worker", "queue_consumer", "queue_producer",
    "migration", "entry_point",
})


def repo_overview(conn: sqlite3.Connection) -> RepoOverview:
    """Return a small structural + semantic overview of the indexed repo."""
    head_row = conn.execute(
        "SELECT value FROM meta WHERE key='last_indexed_commit'"
    ).fetchone()
    head_commit = head_row["value"] if head_row else "0" * 40

    lang_rows = conn.execute(
        "SELECT language, COUNT(*) AS n FROM files WHERE deleted=0 "
        "GROUP BY language ORDER BY n DESC"
    ).fetchall()
    languages = {r["language"]: r["n"] for r in lang_rows}

    pkg_rows = conn.execute(
        """
        SELECT split_pkg AS pkg, COUNT(*) AS n FROM (
            SELECT CASE
                WHEN instr(qualified_name, '.') > 0
                    THEN substr(qualified_name, 1, instr(qualified_name, '.') - 1)
                ELSE qualified_name
            END AS split_pkg
            FROM symbols WHERE is_public=1
        )
        GROUP BY split_pkg ORDER BY n DESC LIMIT 10
        """
    ).fetchall()
    top_packages = [r["pkg"] for r in pkg_rows if r["pkg"]]

    entry_rows = conn.execute(
        "SELECT DISTINCT qualified_name FROM symbols "
        "WHERE name = 'main' AND kind IN ('function', 'async_function') "
        "ORDER BY qualified_name LIMIT 10"
    ).fetchall()
    entry_points = [r["qualified_name"] for r in entry_rows]

    tag_counter: Counter[str] = Counter()
    for r in conn.execute("SELECT role_tags FROM semantic_cache"):
        try:
            tags = json.loads(r["role_tags"]) if r["role_tags"] else []
        except json.JSONDecodeError:
            continue
        for t in tags:
            if t in _FRAMEWORK_SIGNAL_TAGS:
                tag_counter[t] += 1
    framework_signals = [t for t, _ in tag_counter.most_common(5)]

    return RepoOverview(
        head_commit=head_commit,
        languages=languages,
        top_packages=top_packages,
        entry_points=entry_points,
        framework_signals=framework_signals,
    )
