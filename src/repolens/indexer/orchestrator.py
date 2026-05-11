"""Drive a full repo reindex: walk → pool-parse → batched DB write."""
from __future__ import annotations

import multiprocessing as mp
import os
import time
from pathlib import Path

from repolens.indexer.pipeline import index_one_file
from repolens.parsers.base import ParseResult
from repolens.store.connection import open_store
from repolens.store.writes import (
    append_commit_history,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
    write_call_snapshots,
    write_symbol_snapshots,
)
from repolens.walker.walker import walk_repo


def _pool_worker(args: tuple[str, str, str]) -> ParseResult:
    repo_root_str, abs_path_str, language = args
    return index_one_file(
        repo_root=Path(repo_root_str),
        abs_path=Path(abs_path_str),
        language=language,
    )


def full_reindex(
    *,
    repo_root: Path,
    db_path: Path,
    commit_hash: str,
) -> None:
    """Re-index `repo_root` from scratch into `db_path`.

    Truncates the existing index file (caller is responsible for backups if any).
    """
    if db_path.exists():
        db_path.unlink()

    targets = list(walk_repo(repo_root))
    pool_args = [
        (str(repo_root), str(abs_path), language)
        for abs_path, language in targets
    ]
    n_workers = max(1, (os.cpu_count() or 1))

    results: list[ParseResult]
    if n_workers > 1 and len(pool_args) > 1:
        try:
            with mp.Pool(processes=n_workers) as pool:
                results = pool.map(_pool_worker, pool_args)
        except Exception:
            # Fall back to single-process on Windows spawn/pickle issues.
            results = [_pool_worker(a) for a in pool_args]
    else:
        results = [_pool_worker(a) for a in pool_args]

    conn = open_store(db_path)
    try:
        file_id_by_rel: dict[str, int] = {}
        symbol_id_by_qname: dict[str, int] = {}

        with conn:  # one transaction
            # Phase 1: insert files, symbols, imports.
            for r in results:
                if r.error and not r.symbols:
                    conn.execute(
                        "INSERT INTO errors (occurred_at, file_path, error_type, message, traceback)"
                        " VALUES (strftime('%s','now'), ?, ?, ?, NULL)",
                        (r.path, "parse", r.error),
                    )
                    continue
                fid = insert_file(
                    conn, path=r.path, language=r.language, commit_hash=commit_hash,
                )
                file_id_by_rel[r.path] = fid
                for s in r.symbols:
                    sid = insert_symbol(
                        conn,
                        file_id=fid, name=s.name, qualified_name=s.qualified_name,
                        kind=s.kind, signature=s.signature,
                        byte_start=s.byte_start, byte_end=s.byte_end,
                        line_start=s.line_start, line_end=s.line_end,
                        content_hash=s.content_hash, commit_hash=commit_hash,
                        is_public=s.is_public, resolution="full",
                    )
                    symbol_id_by_qname.setdefault(s.qualified_name, sid)
                for imp in r.imports:
                    insert_import(
                        conn, file_id=fid,
                        module=imp.module, imported_name=imp.imported_name, alias=imp.alias,
                    )

            # Phase 2: insert calls now that all symbol ids exist.
            for r in results:
                for c in r.calls:
                    caller_id = symbol_id_by_qname.get(c.caller_qname)
                    if caller_id is None:
                        continue
                    callee_id = symbol_id_by_qname.get(c.callee_qname) if c.callee_qname else None
                    insert_call(
                        conn, caller_id=caller_id,
                        callee_id=callee_id, callee_name=c.callee_name,
                        byte_start=c.byte_start, byte_end=c.byte_end,
                    )

            # Rebuild FTS index so symbol-text searches see the new rows.
            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")

            set_meta(conn, "last_indexed_commit", commit_hash)
            # Capture this commit's symbol + call state for future delta queries.
            write_symbol_snapshots(conn, commit_hash=commit_hash)
            write_call_snapshots(conn, commit_hash=commit_hash)
            # Anchor this commit in the rolling window so changes_since can use
            # it as a cursor immediately after a fresh init / --rebuild.
            append_commit_history(conn, commit_hash=commit_hash, indexed_at=int(time.time()))
    finally:
        conn.close()
