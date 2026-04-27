"""Populate ``stocksync.db`` with realistic demo data.

Used to give the dashboard something to render in local dev, without needing
real Shopify credentials. Wipes any existing demo rows first so it's safe
to re-run.

Run with: ``.venv/Scripts/python seed_demo.py``
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from stocksync import db as db_mod


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def main() -> None:
    conn = db_mod.connect("stocksync.db")

    # Reset everything for a clean demo.
    conn.executescript(
        """
        DELETE FROM sync_items;
        DELETE FROM sync_runs;
        DELETE FROM sku_map;
        DELETE FROM stores;
        """
    )

    # Two stores — one healthy, one with a 30% markup, one disabled.
    now = datetime.now(timezone.utc)
    conn.execute(
        """INSERT INTO stores (name, domain, location_id, markup_pct, in_stock_qty,
                              enabled, update_images, last_sync_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        ("store1", "your-store-1.myshopify.com",
         "gid://shopify/Location/12345678",
         0.0, 25, 1, 0, iso(now - timedelta(hours=4))),
    )
    conn.execute(
        """INSERT INTO stores (name, domain, location_id, markup_pct, in_stock_qty,
                              enabled, update_images, last_sync_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        ("store2", "your-store-2.myshopify.com",
         "gid://shopify/Location/87654321",
         0.30, 50, 1, 1, iso(now - timedelta(hours=4))),
    )

    # Three runs across the last 48h: a successful one, a partial one (some
    # items errored), and an older successful one.
    runs = [
        # (started_offset_hours, duration_min, status, trigger, dry_run)
        (4,  18,  "success", "cron",   0),
        (16, 22,  "partial", "cron",   0),
        (28, 12,  "success", "manual", 1),
    ]
    run_ids: list[int] = []
    for started_h, dur_min, status, trigger, dry in runs:
        started = now - timedelta(hours=started_h)
        finished = started + timedelta(minutes=dur_min)
        cur = conn.execute(
            """INSERT INTO sync_runs (started_at, finished_at, status, trigger, dry_run)
               VALUES (?, ?, ?, ?, ?)""",
            (iso(started), iso(finished), status, trigger, dry),
        )
        run_ids.append(cur.lastrowid)

    # Per-run items — keep small so the dashboard tables stay readable.
    # Format: (run_id, store, handle, sku, action, op, np, oa, na, err)
    items = [
        # Most recent run (run_ids[0]) — mixed actions
        (run_ids[0], "store1", "wilson-evolution-game-ball", "WIL-EVO-29.5",
         "skipped", 64.99, 64.99, 1, 1, None),
        (run_ids[0], "store1", "spalding-tf-1000-classic",   "SPALD-TF1000",
         "updated", 89.99, 79.99, 1, 1, None),
        (run_ids[0], "store1", "molten-bg5000-fiba",         "MOLTEN-BG5000",
         "created", None, 119.99, None, 1, None),
        (run_ids[0], "store1", "anatomic-stripe-shorts-l",   "ANAT-SHORT-L",
         "skipped", 24.95, 24.95, 1, 0, None),
        (run_ids[0], "store1", "discontinued-mouthguard",    "DISC-MG-001",
         "removed_from_source", 7.50, 7.50, 1, 0, None),
        (run_ids[0], "store2", "wilson-evolution-game-ball", "WIL-EVO-29.5",
         "skipped", 84.49, 84.49, 1, 1, None),
        (run_ids[0], "store2", "spalding-tf-1000-classic",   "SPALD-TF1000",
         "updated", 116.99, 103.99, 1, 1, None),
        (run_ids[0], "store2", "molten-bg5000-fiba",         "MOLTEN-BG5000",
         "created", None, 155.99, None, 1, None),

        # Partial run (run_ids[1]) — two errors, one create
        (run_ids[1], "store1", "rebel-cricket-bat-sh",       "REB-BAT-SH",
         "created", None, 199.99, None, 1, None),
        (run_ids[1], "store1", "kookaburra-pads-yth",        "KOOKA-PAD-YTH",
         "error", None, None, None, None,
         "Inventory item not active at location gid://shopify/Location/12345678"),
        (run_ids[1], "store1", "broken-product-no-images",   "BROKEN-001",
         "error", None, None, None, None,
         "GraphQL: Failed to fetch image at https://cdn.shopify.com/.../missing.jpg"),
        (run_ids[1], "store2", "rebel-cricket-bat-sh",       "REB-BAT-SH",
         "created", None, 259.99, None, 1, None),

        # Oldest run (run_ids[2]) — dry run, all skipped
        (run_ids[2], "store1", "wilson-evolution-game-ball", "WIL-EVO-29.5",
         "skipped", 64.99, 64.99, 1, 1, None),
        (run_ids[2], "store1", "spalding-tf-1000-classic",   "SPALD-TF1000",
         "skipped", 89.99, 89.99, 1, 1, None),
    ]

    for (rid, store, handle, sku, action, op, np, oa, na, err) in items:
        conn.execute(
            """INSERT INTO sync_items (
                run_id, store_name, source_handle, source_sku, action,
                old_price, new_price, old_available, new_available, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rid, store, handle, sku, action, op, np, oa, na, err),
        )

    # sku_map cache so the dashboard sees realistic state
    seen_at = iso(now - timedelta(hours=4))
    sku_rows = [
        ("store1", "WIL-EVO-29.5",  "gid://shopify/Product/1001", "gid://shopify/ProductVariant/9001", "gid://shopify/InventoryItem/8001", 64.99, 1),
        ("store1", "SPALD-TF1000",  "gid://shopify/Product/1002", "gid://shopify/ProductVariant/9002", "gid://shopify/InventoryItem/8002", 79.99, 1),
        ("store1", "MOLTEN-BG5000", "gid://shopify/Product/1003", "gid://shopify/ProductVariant/9003", "gid://shopify/InventoryItem/8003", 119.99, 1),
        ("store1", "ANAT-SHORT-L",  "gid://shopify/Product/1004", "gid://shopify/ProductVariant/9004", "gid://shopify/InventoryItem/8004", 24.95, 0),
        ("store1", "DISC-MG-001",   "gid://shopify/Product/1005", "gid://shopify/ProductVariant/9005", "gid://shopify/InventoryItem/8005", 7.50, 0),
        ("store1", "REB-BAT-SH",    "gid://shopify/Product/1006", "gid://shopify/ProductVariant/9006", "gid://shopify/InventoryItem/8006", 199.99, 1),
        ("store2", "WIL-EVO-29.5",  "gid://shopify/Product/2001", "gid://shopify/ProductVariant/7001", "gid://shopify/InventoryItem/6001", 84.49, 1),
        ("store2", "SPALD-TF1000",  "gid://shopify/Product/2002", "gid://shopify/ProductVariant/7002", "gid://shopify/InventoryItem/6002", 103.99, 1),
        ("store2", "MOLTEN-BG5000", "gid://shopify/Product/2003", "gid://shopify/ProductVariant/7003", "gid://shopify/InventoryItem/6003", 155.99, 1),
        ("store2", "REB-BAT-SH",    "gid://shopify/Product/2004", "gid://shopify/ProductVariant/7004", "gid://shopify/InventoryItem/6004", 259.99, 1),
    ]
    for store, sku, p, v, inv, price, avail in sku_rows:
        conn.execute(
            """INSERT INTO sku_map (
                store_name, sku, dest_product_gid, dest_variant_gid,
                dest_inventory_item_gid, last_seen_at,
                last_known_price, last_known_available
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (store, sku, p, v, inv, seen_at, price, avail),
        )

    conn.commit()
    n_runs = conn.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0]
    n_items = conn.execute("SELECT COUNT(*) FROM sync_items").fetchone()[0]
    n_stores = conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0]
    n_skus = conn.execute("SELECT COUNT(*) FROM sku_map").fetchone()[0]
    print(f"Seeded: {n_stores} stores, {n_runs} runs, {n_items} items, {n_skus} sku_map rows")


if __name__ == "__main__":
    main()
