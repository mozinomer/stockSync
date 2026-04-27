"""Orchestrates one sync run.

Lifecycle of a run:

  1. Open ``sync_runs`` row, status=running.
  2. Fetch all source products → ``source_by_sku``.
  3. For each enabled store:
     - For each source SKU, decide create / update / skip.
     - Apply Shopify writes (unless dry-run); update sku_map.last_seen_at.
     - Detect SKUs in sku_map for this store NOT seen this run → mark OOS.
  4. Close ``sync_runs`` with status success / partial / failed.

The diff function ``decide_action`` is pure (no I/O) so it can be unit-tested
against fake source/destination dicts.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from . import db as db_mod
from . import markup
from .config import StoreConfig
from .scraper import fetch_all_products
from .shopify_client import ShopifyClient, ShopifyError

log = logging.getLogger(__name__)

ACTION_CREATED = "created"
ACTION_UPDATED = "updated"
ACTION_SKIPPED = "skipped"
ACTION_REMOVED = "removed_from_source"
ACTION_ERROR = "error"


@dataclass
class Decision:
    action: str
    new_price: float | None = None
    new_available: bool | None = None
    price_changed: bool = False
    availability_changed: bool = False


def decide_action(
    *,
    source_price: float,
    source_available: bool,
    cached_price: float | None,
    cached_available: bool | None,
    markup_pct: float,
) -> Decision:
    """Pure diff: given a source variant + cached destination state, what changed?

    ``cached_*`` may be None on first sight (no sku_map row yet); in that case
    we still emit ``updated`` so the caller will push current values to Shopify.
    """
    target_price = markup.apply(source_price, markup_pct)
    price_changed = (cached_price is None) or (
        round(cached_price, 2) != target_price
    )
    avail_changed = (cached_available is None) or (
        bool(cached_available) != bool(source_available)
    )
    if not price_changed and not avail_changed:
        return Decision(
            action=ACTION_SKIPPED,
            new_price=target_price,
            new_available=source_available,
        )
    return Decision(
        action=ACTION_UPDATED,
        new_price=target_price,
        new_available=source_available,
        price_changed=price_changed,
        availability_changed=avail_changed,
    )


def run(
    *,
    conn: sqlite3.Connection,
    source_url: str,
    stores: Iterable[StoreConfig],
    api_version: str,
    dry_run: bool,
    trigger: str,
) -> int:
    """Execute one sync run end-to-end. Returns the run_id."""
    started_at = _utcnow_iso()
    cur = conn.execute(
        """INSERT INTO sync_runs (started_at, status, trigger, dry_run)
           VALUES (?, 'running', ?, ?)""",
        (started_at, trigger, int(dry_run)),
    )
    run_id = cur.lastrowid
    conn.commit()
    log.info("sync run %d started (dry_run=%s, trigger=%s)", run_id, dry_run, trigger)

    overall_status = "success"

    try:
        source_variants = fetch_all_products(source_url)
        source_by_sku = {v["sku"]: v for v in source_variants}
        log.info("source: %d variants with SKU", len(source_by_sku))

        for store in stores:
            try:
                _sync_store(
                    conn=conn,
                    run_id=run_id,
                    started_at=started_at,
                    store=store,
                    source_by_sku=source_by_sku,
                    api_version=api_version,
                    dry_run=dry_run,
                )
            except Exception:
                log.exception("store %s failed mid-run", store.name)
                overall_status = "partial"

    except Exception as e:
        log.exception("sync run %d failed catastrophically", run_id)
        conn.execute(
            "UPDATE sync_runs SET status = 'failed', finished_at = ? WHERE id = ?",
            (_utcnow_iso(), run_id),
        )
        conn.commit()
        db_mod.sync_to_turso(conn)
        raise

    conn.execute(
        "UPDATE sync_runs SET status = ?, finished_at = ? WHERE id = ?",
        (overall_status, _utcnow_iso(), run_id),
    )
    conn.commit()
    db_mod.sync_to_turso(conn)
    log.info("sync run %d finished: %s", run_id, overall_status)
    return run_id


def _sync_store(
    *,
    conn: sqlite3.Connection,
    run_id: int,
    started_at: str,
    store: StoreConfig,
    source_by_sku: dict[str, dict],
    api_version: str,
    dry_run: bool,
) -> None:
    log.info("[%s] syncing %d source variants", store.name, len(source_by_sku))
    client: ShopifyClient | None = None
    if not dry_run:
        client = ShopifyClient(store.domain, store.token, api_version=api_version)

    for sku, src in source_by_sku.items():
        try:
            _sync_variant(
                conn=conn,
                run_id=run_id,
                started_at=started_at,
                store=store,
                client=client,
                src=src,
                dry_run=dry_run,
            )
        except ShopifyError as e:
            log.error("[%s] sku=%s shopify error: %s", store.name, sku, e)
            _log_item(conn, run_id, store.name, src, ACTION_ERROR, error=str(e))
        except Exception as e:
            log.exception("[%s] sku=%s unexpected error", store.name, sku)
            _log_item(conn, run_id, store.name, src, ACTION_ERROR, error=str(e))

    _handle_removed(
        conn=conn,
        run_id=run_id,
        started_at=started_at,
        store=store,
        client=client,
        dry_run=dry_run,
    )

    conn.execute(
        "UPDATE stores SET last_sync_at = ? WHERE name = ?",
        (_utcnow_iso(), store.name),
    )
    conn.commit()


def _sync_variant(
    *,
    conn: sqlite3.Connection,
    run_id: int,
    started_at: str,
    store: StoreConfig,
    client: ShopifyClient | None,
    src: dict,
    dry_run: bool,
) -> None:
    sku = src["sku"]
    sm = conn.execute(
        """SELECT dest_product_gid, dest_variant_gid, dest_inventory_item_gid,
                  last_known_price, last_known_available
             FROM sku_map WHERE store_name = ? AND sku = ?""",
        (store.name, sku),
    ).fetchone()

    target_price = markup.apply(src["price"], store.markup_pct)
    target_qty = store.in_stock_qty if src["available"] else 0

    if sm is None:
        # Never seen — try Shopify SKU search; if missing there too, create.
        existing = None if (client is None) else client.find_variant_by_sku(sku)
        if existing is None:
            new_ids = _create_in_destination(
                client=client, store=store, src=src,
                target_price=target_price, target_qty=target_qty,
                dry_run=dry_run,
            )
            _upsert_sku_map(
                conn, store.name, sku, new_ids,
                last_seen_at=started_at,
                price=target_price, available=src["available"],
            )
            _log_item(
                conn, run_id, store.name, src, ACTION_CREATED,
                old_price=None, new_price=target_price,
                old_available=None, new_available=src["available"],
            )
            return
        # Found in Shopify but not in our cache — adopt it.
        ids = {
            "dest_product_gid": existing["product_gid"],
            "dest_variant_gid": existing["variant_gid"],
            "dest_inventory_item_gid": existing["inventory_item_gid"],
        }
        cached_price = existing["price"]
        cached_available = None  # we don't trust qty signal cross-location; force update
    else:
        ids = {
            "dest_product_gid": sm["dest_product_gid"],
            "dest_variant_gid": sm["dest_variant_gid"],
            "dest_inventory_item_gid": sm["dest_inventory_item_gid"],
        }
        cached_price = sm["last_known_price"]
        cached_available = (
            None if sm["last_known_available"] is None
            else bool(sm["last_known_available"])
        )

    decision = decide_action(
        source_price=src["price"],
        source_available=src["available"],
        cached_price=cached_price,
        cached_available=cached_available,
        markup_pct=store.markup_pct,
    )

    if decision.action == ACTION_UPDATED and not dry_run and client is not None:
        if decision.price_changed:
            client.update_variant(
                product_gid=ids["dest_product_gid"],
                variant_gid=ids["dest_variant_gid"],
                price=target_price,
            )
        if decision.availability_changed and ids["dest_inventory_item_gid"]:
            client.update_inventory(
                inventory_item_gid=ids["dest_inventory_item_gid"],
                location_id=store.location_id,
                quantity=target_qty,
            )

    _upsert_sku_map(
        conn, store.name, sku, ids,
        last_seen_at=started_at,
        price=target_price, available=src["available"],
    )
    _log_item(
        conn, run_id, store.name, src, decision.action,
        old_price=cached_price, new_price=target_price,
        old_available=cached_available, new_available=src["available"],
    )


def _create_in_destination(
    *,
    client: ShopifyClient | None,
    store: StoreConfig,
    src: dict,
    target_price: float,
    target_qty: int,
    dry_run: bool,
) -> dict:
    """Create the product in the destination and return its IDs.

    During dry runs no write happens; we return a placeholder dict so the
    SQLite caller still has columns to fill (with NULL gids).
    """
    if dry_run or client is None:
        return {
            "dest_product_gid": None,
            "dest_variant_gid": None,
            "dest_inventory_item_gid": None,
        }

    # Image upload is bandwidth-heavy — disabled per-store after the first
    # full sync. Always include images on initial create; honor the flag
    # only on subsequent updates (which currently happen via a separate
    # update_product_content path).
    image_urls = src["images"] if store.update_images else []
    ids = client.create_product(
        title=src["title"],
        body_html=src["body_html"],
        vendor=src["vendor"],
        product_type=src["product_type"],
        tags=src["tags"],
        sku=src["sku"],
        price=target_price,
        image_urls=image_urls,
    )
    inv_id = ids.get("inventory_item_gid")
    if inv_id:
        client.activate_inventory_at_location(
            inventory_item_gid=inv_id,
            location_id=store.location_id,
        )
        client.update_inventory(
            inventory_item_gid=inv_id,
            location_id=store.location_id,
            quantity=target_qty,
        )
    return {
        "dest_product_gid": ids["product_gid"],
        "dest_variant_gid": ids["variant_gid"],
        "dest_inventory_item_gid": inv_id,
    }


def _handle_removed(
    *,
    conn: sqlite3.Connection,
    run_id: int,
    started_at: str,
    store: StoreConfig,
    client: ShopifyClient | None,
    dry_run: bool,
) -> None:
    """Any sku_map row for this store with last_seen_at < this run was not
    in source → set qty=0 in destination and log ``removed_from_source``."""
    rows = conn.execute(
        """SELECT sku, dest_inventory_item_gid, last_known_price, last_known_available
             FROM sku_map
            WHERE store_name = ? AND last_seen_at < ?""",
        (store.name, started_at),
    ).fetchall()

    for row in rows:
        sku = row["sku"]
        inv_id = row["dest_inventory_item_gid"]
        if not dry_run and client is not None and inv_id:
            try:
                client.update_inventory(
                    inventory_item_gid=inv_id,
                    location_id=store.location_id,
                    quantity=0,
                )
            except ShopifyError as e:
                log.error("[%s] failed to zero qty for removed sku=%s: %s",
                          store.name, sku, e)
                conn.execute(
                    """INSERT INTO sync_items (
                          run_id, store_name, source_sku, action, error_message
                       ) VALUES (?, ?, ?, ?, ?)""",
                    (run_id, store.name, sku, ACTION_ERROR, str(e)),
                )
                continue

        conn.execute(
            """INSERT INTO sync_items (
                  run_id, store_name, source_sku, action,
                  old_price, new_price, old_available, new_available
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (run_id, store.name, sku, ACTION_REMOVED,
             row["last_known_price"], row["last_known_price"],
             row["last_known_available"]),
        )
        conn.execute(
            "UPDATE sku_map SET last_known_available = 0 WHERE store_name = ? AND sku = ?",
            (store.name, sku),
        )
    conn.commit()


def _upsert_sku_map(
    conn: sqlite3.Connection,
    store_name: str,
    sku: str,
    ids: dict,
    *,
    last_seen_at: str,
    price: float,
    available: bool,
) -> None:
    conn.execute(
        """INSERT INTO sku_map (
              store_name, sku, dest_product_gid, dest_variant_gid,
              dest_inventory_item_gid, last_seen_at,
              last_known_price, last_known_available
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(store_name, sku) DO UPDATE SET
              dest_product_gid        = COALESCE(excluded.dest_product_gid, sku_map.dest_product_gid),
              dest_variant_gid        = COALESCE(excluded.dest_variant_gid, sku_map.dest_variant_gid),
              dest_inventory_item_gid = COALESCE(excluded.dest_inventory_item_gid, sku_map.dest_inventory_item_gid),
              last_seen_at            = excluded.last_seen_at,
              last_known_price        = excluded.last_known_price,
              last_known_available    = excluded.last_known_available
        """,
        (
            store_name, sku,
            ids.get("dest_product_gid"),
            ids.get("dest_variant_gid"),
            ids.get("dest_inventory_item_gid"),
            last_seen_at, price, int(available),
        ),
    )


def _log_item(
    conn: sqlite3.Connection,
    run_id: int,
    store_name: str,
    src: dict,
    action: str,
    *,
    old_price: float | None = None,
    new_price: float | None = None,
    old_available: bool | None = None,
    new_available: bool | None = None,
    error: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO sync_items (
               run_id, store_name, source_handle, source_sku, action,
               old_price, new_price, old_available, new_available, error_message
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            run_id, store_name, src.get("handle"), src.get("sku"), action,
            old_price, new_price,
            None if old_available is None else int(bool(old_available)),
            None if new_available is None else int(bool(new_available)),
            error,
        ),
    )


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
