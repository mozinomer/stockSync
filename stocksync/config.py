"""Configuration loading: ``.env`` for secrets, ``stores`` table for behavior knobs.

Secrets (domain, token, location_id) live in ``.env`` so they aren't checked in.
Behavior knobs (markup, in_stock_qty, enabled) live in the DB so they can be
edited at runtime via the dashboard without a deploy.

On first run, ``ensure_stores_seeded(conn)`` reads ``STORE{N}_*`` from .env
and inserts the missing rows with default markup_pct=0.0 and in_stock_qty=25.
Subsequent runs leave the DB values alone — .env only updates the
*secret* fields (domain/token/location).
"""
from __future__ import annotations

import logging
import os
import sqlite3
from dataclasses import dataclass

from dotenv import load_dotenv

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoreSecrets:
    name: str
    domain: str
    token: str
    location_id: str


@dataclass
class StoreConfig:
    name: str
    domain: str
    token: str
    location_id: str
    markup_pct: float
    in_stock_qty: int
    enabled: bool
    update_images: bool = True


@dataclass(frozen=True)
class AppConfig:
    source_url: str
    db_path: str
    dry_run: bool
    api_version: str
    stores: tuple[StoreSecrets, ...]


def load() -> AppConfig:
    """Read .env and return the global app config."""
    load_dotenv()
    stores = []
    for n in (1, 2):
        domain = os.getenv(f"STORE{n}_DOMAIN")
        token = os.getenv(f"STORE{n}_TOKEN")
        loc = os.getenv(f"STORE{n}_LOCATION_ID")
        name = os.getenv(f"STORE{n}_NAME", f"store{n}")
        if not (domain and token and loc):
            log.info("STORE%d_* not fully configured; skipping", n)
            continue
        stores.append(StoreSecrets(
            name=name, domain=domain, token=token, location_id=loc,
        ))

    return AppConfig(
        source_url=os.getenv(
            "SOURCE_URL",
            "https://go-4-sports-distribution-australia.myshopify.com/collections/all/products.json",
        ),
        db_path=os.getenv("DB_PATH", "stocksync.db"),
        dry_run=_truthy(os.getenv("DRY_RUN", "true")),
        api_version=os.getenv("SHOPIFY_API_VERSION", "2025-01"),
        stores=tuple(stores),
    )


def _truthy(s: str) -> bool:
    return (s or "").strip().lower() in {"1", "true", "yes", "on"}


def ensure_stores_seeded(conn: sqlite3.Connection, secrets: list[StoreSecrets]) -> None:
    """Insert any new stores from .env; refresh secret fields on existing rows."""
    for s in secrets:
        existing = conn.execute(
            "SELECT name FROM stores WHERE name = ?", (s.name,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """INSERT INTO stores (name, domain, location_id, markup_pct,
                                      in_stock_qty, enabled)
                   VALUES (?, ?, ?, 0.0, 25, 1)""",
                (s.name, s.domain, s.location_id),
            )
            log.info("seeded store %s", s.name)
        else:
            conn.execute(
                "UPDATE stores SET domain = ?, location_id = ? WHERE name = ?",
                (s.domain, s.location_id, s.name),
            )
    conn.commit()


def load_store_configs(
    conn: sqlite3.Connection, secrets: list[StoreSecrets],
) -> list[StoreConfig]:
    """Merge .env secrets with DB behavior knobs; only enabled stores are returned."""
    secrets_by_name = {s.name: s for s in secrets}
    rows = conn.execute("SELECT * FROM stores ORDER BY name").fetchall()
    out = []
    for row in rows:
        sec = secrets_by_name.get(row["name"])
        if sec is None:
            log.warning("DB store %s has no .env secrets; skipping", row["name"])
            continue
        if not row["enabled"]:
            continue
        # Older DBs may not have the update_images column. Default to True.
        update_images = True
        try:
            update_images = bool(row["update_images"])
        except (KeyError, IndexError):
            pass
        out.append(StoreConfig(
            name=row["name"],
            domain=row["domain"],
            token=sec.token,
            location_id=row["location_id"],
            markup_pct=row["markup_pct"],
            in_stock_qty=row["in_stock_qty"],
            enabled=bool(row["enabled"]),
            update_images=update_images,
        ))
    return out
