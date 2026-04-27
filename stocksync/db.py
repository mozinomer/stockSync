"""SQLite / Turso connection + schema bootstrap.

The schema is created on first connection via ``CREATE TABLE IF NOT EXISTS``,
so ``connect(path)`` is the only entrypoint callers need.

Two backends are supported, picked at runtime:

  * **Local SQLite** (default) — used for dev, tests, and any environment
    where ``TURSO_DATABASE_URL`` is unset. Plain ``sqlite3`` module.
  * **Turso (libsql)** — used in production. When ``TURSO_DATABASE_URL`` and
    ``TURSO_AUTH_TOKEN`` are provided, we open an embedded replica via
    ``libsql_experimental``. Its ``Connection`` doesn't quite match
    ``sqlite3.Connection`` (no ``row_factory``, rows come back as plain
    tuples), so we wrap it in ``_TursoConn`` below to expose the same
    ``row["column"]`` access the rest of the codebase relies on. Calling
    ``conn.sync()`` pushes local writes to Turso and pulls remote changes.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,
    trigger     TEXT NOT NULL,
    dry_run     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sync_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        INTEGER NOT NULL REFERENCES sync_runs(id),
    store_name    TEXT NOT NULL,
    source_handle TEXT,
    source_sku    TEXT,
    action        TEXT NOT NULL,
    old_price     REAL,
    new_price     REAL,
    old_available INTEGER,
    new_available INTEGER,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_sync_items_run    ON sync_items(run_id);
CREATE INDEX IF NOT EXISTS idx_sync_items_action ON sync_items(action);

CREATE TABLE IF NOT EXISTS stores (
    name          TEXT PRIMARY KEY,
    domain        TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    markup_pct    REAL NOT NULL DEFAULT 0.0,
    in_stock_qty  INTEGER NOT NULL DEFAULT 25,
    enabled       INTEGER NOT NULL DEFAULT 1,
    update_images INTEGER NOT NULL DEFAULT 1,
    last_sync_at  TEXT
);

CREATE TABLE IF NOT EXISTS sku_map (
    store_name              TEXT NOT NULL,
    sku                     TEXT NOT NULL,
    dest_product_gid        TEXT,
    dest_variant_gid        TEXT,
    dest_inventory_item_gid TEXT,
    last_seen_at            TEXT NOT NULL,
    last_known_price        REAL,
    last_known_available    INTEGER,
    PRIMARY KEY (store_name, sku)
);
"""


# --- libsql adapter ---------------------------------------------------------
# libsql_experimental.Connection is close to sqlite3.Connection but rejects
# `.row_factory = sqlite3.Row` and returns rows as plain tuples. The rest of
# our code does `row["column_name"]`, so we wrap each fetched row in a small
# adapter that supports both index and dict access.


class _TursoRow:
    """Tuple-backed row with sqlite3.Row-compatible access."""

    __slots__ = ("_row", "_cols")

    def __init__(self, row: tuple, cols: list[str]):
        self._row = row
        self._cols = cols

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._row[key]
        try:
            idx = self._cols.index(key)
        except ValueError as e:
            raise KeyError(key) from e
        return self._row[idx]

    def __iter__(self):
        return iter(self._row)

    def __len__(self):
        return len(self._row)

    def keys(self):
        return list(self._cols)

    def get(self, key, default=None):
        try:
            return self[key]
        except (KeyError, IndexError):
            return default


class _TursoCursor:
    """Wraps a libsql cursor so fetchone/fetchall yield ``_TursoRow``."""

    def __init__(self, cursor: Any):
        self._cursor = cursor

    def _columns(self) -> list[str]:
        desc = getattr(self._cursor, "description", None)
        if not desc:
            return []
        return [d[0] for d in desc]

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        return _TursoRow(tuple(row), self._columns())

    def fetchall(self):
        cols = self._columns()
        return [_TursoRow(tuple(r), cols) for r in self._cursor.fetchall()]

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    def close(self):
        close = getattr(self._cursor, "close", None)
        if callable(close):
            close()


class _TursoConn:
    """Adapter exposing the slice of sqlite3.Connection the codebase uses."""

    def __init__(self, conn: Any):
        self._conn = conn

    def execute(self, sql: str, params: Any = ()) -> _TursoCursor:
        return _TursoCursor(self._conn.execute(sql, params))

    def executescript(self, script: str):
        # libsql_experimental.Connection has supported executescript since
        # ~v0.0.40, but if we land on an older runtime, fall back to splitting
        # on ';' and executing each statement (our schema has no semicolons in
        # string literals, so this is safe).
        es = getattr(self._conn, "executescript", None)
        if callable(es):
            return es(script)
        for stmt in (s.strip() for s in script.split(";")):
            if stmt:
                self._conn.execute(stmt)

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        rb = getattr(self._conn, "rollback", None)
        if callable(rb):
            return rb()

    def sync(self):
        sync = getattr(self._conn, "sync", None)
        if callable(sync):
            sync()

    def close(self):
        close = getattr(self._conn, "close", None)
        if callable(close):
            close()


# --- public API -------------------------------------------------------------


def connect(
    path: str | Path,
    *,
    turso_url: str | None = None,
    turso_token: str | None = None,
) -> Any:
    """Open (or create) the DB at ``path`` and ensure the schema exists.

    If ``turso_url`` and ``turso_token`` are supplied (or present in the
    environment as ``TURSO_DATABASE_URL`` / ``TURSO_AUTH_TOKEN``), an embedded
    libsql replica is opened, wrapped in ``_TursoConn`` for sqlite3 API parity
    on row access. Calling ``sync_to_turso(conn)`` later pushes writes up.
    Otherwise we fall back to plain ``sqlite3``.
    """
    turso_url = turso_url or os.getenv("TURSO_DATABASE_URL")
    turso_token = turso_token or os.getenv("TURSO_AUTH_TOKEN")

    if turso_url and turso_token:
        try:
            import libsql_experimental as libsql  # type: ignore[import-not-found]
        except ImportError as e:
            raise RuntimeError(
                "TURSO_DATABASE_URL is set but libsql-experimental is not "
                'installed. Run `pip install -e ".[turso]"`.'
            ) from e
        raw = libsql.connect(str(path), sync_url=turso_url, auth_token=turso_token)
        # Pull the current remote state into the replica before we start.
        raw.sync()
        conn: Any = _TursoConn(raw)
    else:
        conn = sqlite3.connect(str(path))
        conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    return conn


def _migrate(conn: Any) -> None:
    """Apply idempotent ALTER TABLE migrations.

    SQLite's ``CREATE TABLE IF NOT EXISTS`` won't add new columns to tables
    that already exist, so any column added after v0.1 needs an explicit
    ``ALTER TABLE … ADD COLUMN`` here. We just try the ALTER and ignore the
    "duplicate column" error if it's already there — more portable than
    ``PRAGMA table_info`` (which returns a different shape on libsql/Turso).
    """
    _add_column_if_missing(
        conn, "stores", "update_images",
        "INTEGER NOT NULL DEFAULT 1",
    )


def _add_column_if_missing(conn: Any, table: str, column: str, decl: str) -> None:
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    except Exception as e:
        msg = str(e).lower()
        # SQLite says "duplicate column name", libsql echoes the same.
        if "duplicate column" in msg or "already exists" in msg:
            return
        raise


def sync_to_turso(conn: Any) -> None:
    """Push local writes to Turso. No-op for plain sqlite3 connections."""
    sync = getattr(conn, "sync", None)
    if callable(sync):
        sync()


@contextmanager
def transaction(conn: Any) -> Iterator[Any]:
    """Commit on clean exit, rollback on exception."""
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
