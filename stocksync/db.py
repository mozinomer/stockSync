"""SQLite / Turso connection + schema bootstrap.

The schema is created on first connection via ``CREATE TABLE IF NOT EXISTS``,
so ``connect(path)`` is the only entrypoint callers need.

Two backends are supported, picked at runtime:

  * **Local SQLite** (default) — used for dev, tests, and any environment
    where ``TURSO_DATABASE_URL`` is unset. Plain ``sqlite3`` module.
  * **Turso (libsql)** — used in production. When ``TURSO_DATABASE_URL`` and
    ``TURSO_AUTH_TOKEN`` are provided, we open an embedded replica via
    ``libsql_experimental`` so the existing ``sqlite3.Connection`` API works
    unchanged. Calling ``conn.sync()`` pushes local writes to Turso and pulls
    any remote changes; the sync engine does this once at the end of a run.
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


def connect(
    path: str | Path,
    *,
    turso_url: str | None = None,
    turso_token: str | None = None,
) -> Any:
    """Open (or create) the DB at ``path`` and ensure the schema exists.

    If ``turso_url`` and ``turso_token`` are supplied (or present in the
    environment as ``TURSO_DATABASE_URL`` / ``TURSO_AUTH_TOKEN``), an embedded
    libsql replica is opened — ``conn.sync()`` will be available to push to
    Turso. Otherwise we fall back to plain ``sqlite3``.
    """
    turso_url = turso_url or os.getenv("TURSO_DATABASE_URL")
    turso_token = turso_token or os.getenv("TURSO_AUTH_TOKEN")

    if turso_url and turso_token:
        try:
            import libsql_experimental as libsql  # type: ignore[import-not-found]
        except ImportError as e:
            raise RuntimeError(
                "TURSO_DATABASE_URL is set but libsql-experimental is not "
                "installed. Run `pip install -e \".[turso]\"`."
            ) from e
        conn = libsql.connect(str(path), sync_url=turso_url, auth_token=turso_token)
        # Pull the current remote state into the replica before we start.
        conn.sync()
    else:
        conn = sqlite3.connect(str(path))

    # Both backends accept this row factory.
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
    ``ALTER TABLE … ADD COLUMN`` here. The presence check uses
    ``PRAGMA table_info`` so re-running is a no-op.
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(stores)").fetchall()}
    if "update_images" not in cols:
        conn.execute(
            "ALTER TABLE stores ADD COLUMN update_images INTEGER NOT NULL DEFAULT 1"
        )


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
