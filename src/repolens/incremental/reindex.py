"""Drive an incremental update of the L1 index from the last indexed commit to HEAD."""
from __future__ import annotations

import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from repolens.incremental.diff import DiffEntry, diff_files_between
from repolens.incremental.reverse_deps import compute_reverse_deps
from repolens.indexer.orchestrator import full_reindex
from repolens.indexer.pipeline import index_one_file
from repolens.store.connection import open_store
from repolens.store.writes import (
    append_commit_history,
    delete_file_and_all_records,
    insert_call,
    insert_file,
    insert_import,
    insert_symbol,
    set_meta,
    write_call_snapshots,
    write_symbol_snapshots,
)
from repolens.util.git import head_commit_hash
from repolens.util.hashing import content_hash
from repolens.walker.walker import EXTENSION_TO_LANGUAGE


def _capture_snapshot(conn: sqlite3.Connection, *, commit_hash: str) -> None:
    """Write symbol + call snapshots for `commit_hash`. Idempotent."""
    write_symbol_snapshots(conn, commit_hash=commit_hash)
    write_call_snapshots(conn, commit_hash=commit_hash)


@dataclass
class IncrementalResult:
    full_rebuild: bool
    reindexed_files: set[str] = field(default_factory=set)
    deleted_files: set[str] = field(default_factory=set)
    elapsed_seconds: float = 0.0


def _classify_changes(entries: list[DiffEntry]) -> tuple[set[str], set[str]]:
    """Return (changed_or_added_or_renamed_paths, deleted_or_old_rename_paths)."""
    changed: set[str] = set()
    deleted: set[str] = set()
    for e in entries:
        if e.status in ("A", "M", "T"):
            changed.add(e.path)
        elif e.status == "D":
            deleted.add(e.path)
        elif e.status in ("R", "C"):
            changed.add(e.path)
            if e.old_path is not None:
                deleted.add(e.old_path)
    return changed, deleted


def _is_drifted_excluding(
    conn: sqlite3.Connection,
    *,
    repo_root: Path,
    last_indexed: str,
    head: str,
    exclude_paths: set[str],
    jump_horizon: int = 10,
    sample_size: int = 5,
) -> bool:
    """Drift check that skips files we know are legitimately deleted/moved.

    Mirrors `is_drifted` but filters `exclude_paths` out of the content-hash
    sample so that files deleted in the current diff don't trigger a false
    positive (those files are expected to be absent from disk).
    """
    # Count commits between last_indexed and head; if too many, force full rebuild.
    try:
        result = subprocess.run(
            ["git", "rev-list", "--count", f"{last_indexed}..{head}"],
            cwd=repo_root, check=True, capture_output=True, text=True,
        )
        distance = int(result.stdout.strip())
    except (subprocess.CalledProcessError, ValueError):
        return True
    if distance > jump_horizon:
        return True

    # Content-hash sampling: exclude legitimately deleted files.
    placeholders = ",".join("?" * len(exclude_paths)) if exclude_paths else None
    exclude_clause = (
        f"AND f.path NOT IN ({placeholders})" if placeholders else ""
    )
    rows = conn.execute(
        f"""
        SELECT f.path AS path,
               s.content_hash AS stored_hash,
               s.byte_start AS byte_start,
               s.byte_end AS byte_end
        FROM files f
        JOIN symbols s ON s.file_id = f.id
        WHERE 1=1 {exclude_clause}
        ORDER BY RANDOM() LIMIT ?
        """,
        (*list(exclude_paths), sample_size),
    ).fetchall()
    if not rows:
        return False

    mismatches = 0
    for r in rows:
        abs_path = repo_root / r["path"]
        if not abs_path.exists():
            return True  # unexpected deletion — genuine drift
        try:
            file_bytes = abs_path.read_bytes()
        except OSError:
            mismatches += 1
            continue
        if r["byte_end"] > len(file_bytes):
            return True
        slice_bytes = file_bytes[r["byte_start"]: r["byte_end"]]
        slice_text = slice_bytes.decode("utf-8", errors="replace")
        if content_hash(slice_text) != r["stored_hash"]:
            mismatches += 1
    return mismatches > len(rows) // 2


def _language_for(path: str) -> str | None:
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return EXTENSION_TO_LANGUAGE.get(suffix)


def _do_full_rebuild(
    *, repo_root: Path, db_path: Path, head: str, t0: float,
) -> IncrementalResult:
    full_reindex(repo_root=repo_root, db_path=db_path, commit_hash=head)
    conn = open_store(db_path)
    try:
        with conn:
            _capture_snapshot(conn, commit_hash=head)
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
    finally:
        conn.close()
    return IncrementalResult(full_rebuild=True, elapsed_seconds=time.monotonic() - t0)


def incremental_reindex(
    *,
    repo_root: Path,
    db_path: Path,
) -> IncrementalResult:
    """Update the index in-place from `meta.last_indexed_commit` to HEAD.

    Falls back to `full_reindex` when drift is detected, when no
    `last_indexed_commit` is recorded, or when the database doesn't exist.
    """
    t0 = time.monotonic()
    head = head_commit_hash(repo_root)
    if head is None:
        raise RuntimeError(f"{repo_root} is not a git repository")

    if not db_path.exists():
        return _do_full_rebuild(repo_root=repo_root, db_path=db_path, head=head, t0=t0)

    conn = open_store(db_path)
    try:
        last_row = conn.execute(
            "SELECT value FROM meta WHERE key='last_indexed_commit'"
        ).fetchone()
        last_indexed = last_row["value"] if last_row else None
    finally:
        conn.close()

    if last_indexed is None:
        return _do_full_rebuild(repo_root=repo_root, db_path=db_path, head=head, t0=t0)

    # Compute the diff first to validate commit reachability.  If git can't
    # resolve last_indexed..head (unknown / garbage SHA), CalledProcessError is
    # raised and we fall back to a full rebuild.
    try:
        entries = diff_files_between(repo_root, last_indexed, head)
    except subprocess.CalledProcessError:
        return _do_full_rebuild(repo_root=repo_root, db_path=db_path, head=head, t0=t0)

    # Determine which files were legitimately deleted in the diff so the drift
    # sampler doesn't false-positive on them (deleted files won't exist on disk).
    _, pre_deleted = _classify_changes(entries)

    # Drift check: detects out-of-band mutations (e.g. git reset to another
    # branch) that aren't visible in last_indexed..head.  We skip the check
    # when last_indexed == head (no diff) to avoid false positives.
    if last_indexed != head:
        conn = open_store(db_path)
        try:
            drifted = _is_drifted_excluding(
                conn,
                repo_root=repo_root,
                last_indexed=last_indexed,
                head=head,
                exclude_paths=pre_deleted,
            )
        finally:
            conn.close()
        if drifted:
            return _do_full_rebuild(repo_root=repo_root, db_path=db_path, head=head, t0=t0)
    if not entries:
        conn = open_store(db_path)
        try:
            with conn:
                _capture_snapshot(conn, commit_hash=head)
                append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
        finally:
            conn.close()
        return IncrementalResult(full_rebuild=False, elapsed_seconds=time.monotonic() - t0)

    changed, deleted = _classify_changes(entries)

    conn = open_store(db_path)
    try:
        deps = compute_reverse_deps(conn, changed_files=changed | deleted)
    finally:
        conn.close()

    # The set of files we will reparse: everything in deps that still exists
    # (deleted files are not reparsed; they're just dropped from the index).
    reparse: set[str] = {p for p in deps if p not in deleted and (repo_root / p).exists()}

    conn = open_store(db_path)
    try:
        with conn:
            # Step 1: drop deleted + reparse files entirely from the index.
            for path in deleted:
                delete_file_and_all_records(conn, path=path)
            for path in reparse:
                delete_file_and_all_records(conn, path=path)

            # Step 2: re-parse + insert each reparse-target file.
            results = []
            for path in sorted(reparse):
                language = _language_for(path)
                if language is None:
                    continue
                result = index_one_file(
                    repo_root=repo_root,
                    abs_path=repo_root / path,
                    language=language,
                )
                results.append(result)
                if result.error and not result.symbols:
                    conn.execute(
                        "INSERT INTO errors (occurred_at, file_path, error_type, message, traceback)"
                        " VALUES (strftime('%s','now'), ?, ?, ?, NULL)",
                        (result.path, "parse", result.error),
                    )
                    continue
                fid = insert_file(
                    conn, path=result.path, language=result.language, commit_hash=head,
                )
                for s in result.symbols:
                    insert_symbol(
                        conn,
                        file_id=fid, name=s.name, qualified_name=s.qualified_name,
                        kind=s.kind, signature=s.signature,
                        byte_start=s.byte_start, byte_end=s.byte_end,
                        line_start=s.line_start, line_end=s.line_end,
                        content_hash=s.content_hash, commit_hash=head,
                        is_public=s.is_public, resolution="full",
                    )
                for imp in result.imports:
                    insert_import(
                        conn, file_id=fid,
                        module=imp.module, imported_name=imp.imported_name, alias=imp.alias,
                    )

            # Step 3: re-link calls in the just-reparsed files.
            # Refresh the qname→id map with all known symbols (including those
            # in untouched files; they may still be the callee target).
            full_map_rows = conn.execute(
                "SELECT id, qualified_name FROM symbols"
            ).fetchall()
            full_map = {r["qualified_name"]: r["id"] for r in full_map_rows}

            for r in results:
                for c in r.calls:
                    caller_id = full_map.get(c.caller_qname)
                    if caller_id is None:
                        continue
                    callee_id = full_map.get(c.callee_qname) if c.callee_qname else None
                    insert_call(
                        conn, caller_id=caller_id,
                        callee_id=callee_id, callee_name=c.callee_name,
                        byte_start=c.byte_start, byte_end=c.byte_end,
                    )

            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")

            set_meta(conn, "last_indexed_commit", head)
            _capture_snapshot(conn, commit_hash=head)
            append_commit_history(conn, commit_hash=head, indexed_at=int(time.time()))
    finally:
        conn.close()

    return IncrementalResult(
        full_rebuild=False,
        reindexed_files=reparse,
        deleted_files=deleted,
        elapsed_seconds=time.monotonic() - t0,
    )
