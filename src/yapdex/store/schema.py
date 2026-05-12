"""SQLite schema for the L1 structural index.

L2/L3 tables are added in later plans. Bumping SCHEMA_VERSION requires a
migration step in connection.py.
"""
from __future__ import annotations

SCHEMA_VERSION = 5

SCHEMA_STATEMENTS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS files (
        id                   INTEGER PRIMARY KEY,
        path                 TEXT UNIQUE NOT NULL,
        language             TEXT NOT NULL,
        last_modified_commit TEXT NOT NULL,
        deleted              INTEGER NOT NULL DEFAULT 0
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);",
    """
    CREATE TABLE IF NOT EXISTS symbols (
        id              INTEGER PRIMARY KEY,
        file_id         INTEGER NOT NULL REFERENCES files(id),
        name            TEXT NOT NULL,
        qualified_name  TEXT NOT NULL,
        kind            TEXT NOT NULL,
        signature       TEXT,
        byte_start      INTEGER NOT NULL,
        byte_end        INTEGER NOT NULL,
        line_start      INTEGER NOT NULL,
        line_end        INTEGER NOT NULL,
        content_hash    TEXT NOT NULL,
        commit_hash     TEXT NOT NULL,
        is_public       INTEGER NOT NULL DEFAULT 1,
        resolution      TEXT NOT NULL DEFAULT 'full'
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_symbols_name          ON symbols(name);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_qname         ON symbols(qualified_name);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_file          ON symbols(file_id);",
    "CREATE INDEX IF NOT EXISTS idx_symbols_content_hash  ON symbols(content_hash);",
    """
    CREATE TABLE IF NOT EXISTS calls (
        id           INTEGER PRIMARY KEY,
        caller_id    INTEGER NOT NULL REFERENCES symbols(id),
        callee_id    INTEGER REFERENCES symbols(id),
        callee_name  TEXT NOT NULL,
        byte_start   INTEGER NOT NULL,
        byte_end     INTEGER NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_calls_caller       ON calls(caller_id);",
    "CREATE INDEX IF NOT EXISTS idx_calls_callee       ON calls(callee_id);",
    "CREATE INDEX IF NOT EXISTS idx_calls_callee_name  ON calls(callee_name);",
    """
    CREATE TABLE IF NOT EXISTS imports (
        id             INTEGER PRIMARY KEY,
        file_id        INTEGER NOT NULL REFERENCES files(id),
        module         TEXT NOT NULL,
        imported_name  TEXT,
        alias          TEXT
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_imports_file    ON imports(file_id);",
    "CREATE INDEX IF NOT EXISTS idx_imports_module  ON imports(module);",
    """
    CREATE TABLE IF NOT EXISTS errors (
        id           INTEGER PRIMARY KEY,
        occurred_at  INTEGER NOT NULL,
        file_path    TEXT,
        error_type   TEXT NOT NULL,
        message      TEXT NOT NULL,
        traceback    TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS commit_history (
        seq         INTEGER PRIMARY KEY,
        commit_hash TEXT UNIQUE NOT NULL,
        indexed_at  INTEGER NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_commit_history_hash ON commit_history(commit_hash);",
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
        name,
        qualified_name,
        signature,
        content='symbols',
        content_rowid='id',
        tokenize='porter'
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS semantic_cache (
        content_hash    TEXT PRIMARY KEY,
        summary         TEXT NOT NULL,
        role_tags       TEXT NOT NULL,
        side_effects    TEXT,
        confidence      REAL NOT NULL,
        generated_at    INTEGER NOT NULL,
        generator_model TEXT NOT NULL
    );
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS semantic_cache_fts USING fts5(
        summary,
        content='semantic_cache',
        content_rowid='rowid',
        tokenize='porter'
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS l2_queue (
        content_hash TEXT PRIMARY KEY,
        enqueued_at  INTEGER NOT NULL,
        attempts     INTEGER NOT NULL DEFAULT 0,
        last_error   TEXT
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_l2_queue_attempts ON l2_queue(attempts, enqueued_at);",
    """
    CREATE TABLE IF NOT EXISTS symbol_snapshots (
        commit_hash    TEXT NOT NULL,
        qualified_name TEXT NOT NULL,
        content_hash   TEXT NOT NULL,
        signature      TEXT,
        file_path      TEXT NOT NULL,
        kind           TEXT NOT NULL,
        is_public      INTEGER NOT NULL,
        PRIMARY KEY (commit_hash, qualified_name)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_snap_commit ON symbol_snapshots(commit_hash);",
    "CREATE INDEX IF NOT EXISTS idx_snap_qname ON symbol_snapshots(qualified_name);",
    "CREATE INDEX IF NOT EXISTS idx_snap_content_hash ON symbol_snapshots(content_hash);",
    """
    CREATE TABLE IF NOT EXISTS call_snapshots (
        commit_hash   TEXT NOT NULL,
        caller_qname  TEXT NOT NULL,
        callee_qname  TEXT NOT NULL,
        PRIMARY KEY (commit_hash, caller_qname, callee_qname)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_callsnap_commit ON call_snapshots(commit_hash);",
    f"INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '{SCHEMA_VERSION}');",
]
