"""Diff two snapshot sets (symbol + call) into a structured delta.

Returns plain dicts so the caller can convert to whatever output type makes
sense (the MCP `changes_since` tool wraps them into pydantic models).
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict


def _load_symbol_snapshot(
    conn: sqlite3.Connection, commit_hash: str,
) -> dict[str, dict]:
    rows = conn.execute(
        """
        SELECT qualified_name, content_hash, signature, file_path, kind, is_public
        FROM symbol_snapshots WHERE commit_hash = ?
        """,
        (commit_hash,),
    ).fetchall()
    return {r["qualified_name"]: dict(r) for r in rows}


def _load_call_snapshot(
    conn: sqlite3.Connection, commit_hash: str,
) -> set[tuple[str, str]]:
    rows = conn.execute(
        "SELECT caller_qname, callee_qname FROM call_snapshots WHERE commit_hash = ?",
        (commit_hash,),
    ).fetchall()
    return {(r["caller_qname"], r["callee_qname"]) for r in rows}


def _pair_renames(
    removed: dict[str, dict],
    added: dict[str, dict],
) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    """Greedy rename detection by content_hash.

    Returns (renames, remaining_removed, remaining_added).
    """
    by_hash_removed: dict[str, list[str]] = defaultdict(list)
    for qname, row in removed.items():
        by_hash_removed[row["content_hash"]].append(qname)
    by_hash_added: dict[str, list[str]] = defaultdict(list)
    for qname, row in added.items():
        by_hash_added[row["content_hash"]].append(qname)

    renames: list[dict] = []
    rem_removed = dict(removed)
    rem_added = dict(added)

    for content_hash, removed_list in by_hash_removed.items():
        added_list = by_hash_added.get(content_hash, [])
        if not added_list:
            continue
        n = min(len(removed_list), len(added_list))
        for i in range(n):
            fr = removed_list[i]
            to = added_list[i]
            renames.append({
                "from_qualified_name": fr,
                "to_qualified_name": to,
                "content_hash": content_hash,
            })
            rem_removed.pop(fr, None)
            rem_added.pop(to, None)
    return renames, rem_removed, rem_added


def _symbol_dict_for(row: dict) -> dict:
    """Convert a snapshot row into the shape the caller wants for added/removed."""
    return {
        "qualified_name": row["qualified_name"],
        "content_hash": row["content_hash"],
        "signature": row.get("signature"),
        "file_path": row["file_path"],
        "kind": row.get("kind", "function"),
        "is_public": bool(row.get("is_public", True)),
    }


def compute_delta(
    conn: sqlite3.Connection,
    *,
    from_commit: str,
    to_commit: str,
) -> dict:
    """Compute the symbol + edge delta between two commit snapshots.

    Returns a dict with keys: added_symbols, removed_symbols, renames,
    signature_changes, added_edges, removed_edges.
    """
    from_syms = _load_symbol_snapshot(conn, from_commit)
    to_syms = _load_symbol_snapshot(conn, to_commit)

    from_qnames = set(from_syms.keys())
    to_qnames = set(to_syms.keys())

    added_qnames = to_qnames - from_qnames
    removed_qnames = from_qnames - to_qnames
    common_qnames = from_qnames & to_qnames

    signature_changes: list[dict] = []
    for qname in common_qnames:
        fr = from_syms[qname]
        to = to_syms[qname]
        if fr["content_hash"] != to["content_hash"] and fr.get("signature") != to.get("signature"):
            signature_changes.append({
                "qualified_name": qname,
                "from_signature": fr.get("signature"),
                "to_signature": to.get("signature"),
            })

    added = {q: to_syms[q] for q in added_qnames}
    removed = {q: from_syms[q] for q in removed_qnames}

    renames, rem_removed, rem_added = _pair_renames(removed, added)

    added_edges_set = _load_call_snapshot(conn, to_commit) - _load_call_snapshot(conn, from_commit)
    removed_edges_set = _load_call_snapshot(conn, from_commit) - _load_call_snapshot(conn, to_commit)
    added_edges = [
        {"caller_qualified_name": c, "callee_qualified_name": e}
        for c, e in sorted(added_edges_set)
    ]
    removed_edges = [
        {"caller_qualified_name": c, "callee_qualified_name": e}
        for c, e in sorted(removed_edges_set)
    ]

    return {
        "added_symbols": [_symbol_dict_for(r) for r in rem_added.values()],
        "removed_symbols": [_symbol_dict_for(r) for r in rem_removed.values()],
        "renames": renames,
        "signature_changes": signature_changes,
        "added_edges": added_edges,
        "removed_edges": removed_edges,
    }
