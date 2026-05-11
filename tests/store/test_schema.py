import sqlite3

from repolens.store.schema import SCHEMA_STATEMENTS, SCHEMA_VERSION


def test_schema_version_is_int():
    assert isinstance(SCHEMA_VERSION, int)
    assert SCHEMA_VERSION >= 1


def test_schema_executes_cleanly_on_empty_db(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()


def test_required_tables_exist_after_schema_apply(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert {"meta", "files", "symbols", "calls", "imports", "errors"}.issubset(names)


def test_meta_has_schema_version_row_after_init(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    row = cur.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    assert row is not None
    assert int(row["value"]) == SCHEMA_VERSION


def test_commit_history_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert "commit_history" in names


def test_commit_history_columns(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    cols = {r["name"] for r in cur.execute("PRAGMA table_info(commit_history)")}
    assert {"seq", "commit_hash", "indexed_at"}.issubset(cols)


def test_symbols_fts_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name = 'symbols_fts'"
    ).fetchall()
    assert rows, "symbols_fts virtual table not created"


def test_symbol_snapshots_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='symbol_snapshots'"
    ).fetchall()
    assert rows


def test_call_snapshots_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='call_snapshots'"
    ).fetchall()
    assert rows


def test_schema_version_is_5():
    assert SCHEMA_VERSION == 5


def test_semantic_cache_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='semantic_cache'"
    ).fetchall()
    assert rows


def test_semantic_cache_fts_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='semantic_cache_fts'"
    ).fetchall()
    assert rows


def test_l2_queue_table_exists(memory_db: sqlite3.Connection):
    cur = memory_db.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.executescript(stmt)
    memory_db.commit()
    rows = cur.execute(
        "SELECT name FROM sqlite_master WHERE name='l2_queue'"
    ).fetchall()
    assert rows
