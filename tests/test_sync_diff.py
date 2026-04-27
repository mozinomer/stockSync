"""Tests for the pure ``decide_action`` diff function and end-to-end dry runs."""
import sqlite3

import pytest

from stocksync import db as db_mod
from stocksync import sync
from stocksync.config import StoreConfig


# --- pure diff ----------------------------------------------------------------

def test_no_changes_yields_skipped():
    d = sync.decide_action(
        source_price=10.0, source_available=True,
        cached_price=10.0, cached_available=True, markup_pct=0.0,
    )
    assert d.action == sync.ACTION_SKIPPED


def test_price_change_yields_updated():
    d = sync.decide_action(
        source_price=12.0, source_available=True,
        cached_price=10.0, cached_available=True, markup_pct=0.0,
    )
    assert d.action == sync.ACTION_UPDATED
    assert d.price_changed is True
    assert d.availability_changed is False
    assert d.new_price == 12.0


def test_availability_change_yields_updated():
    d = sync.decide_action(
        source_price=10.0, source_available=False,
        cached_price=10.0, cached_available=True, markup_pct=0.0,
    )
    assert d.action == sync.ACTION_UPDATED
    assert d.price_changed is False
    assert d.availability_changed is True
    assert d.new_available is False


def test_first_sight_with_no_cache_yields_updated():
    d = sync.decide_action(
        source_price=10.0, source_available=True,
        cached_price=None, cached_available=None, markup_pct=0.0,
    )
    assert d.action == sync.ACTION_UPDATED
    assert d.price_changed is True
    assert d.availability_changed is True


def test_markup_is_applied_to_target_price():
    d = sync.decide_action(
        source_price=10.0, source_available=True,
        cached_price=13.5, cached_available=True, markup_pct=0.35,
    )
    # cached already matches the marked-up target → skipped
    assert d.action == sync.ACTION_SKIPPED
    assert d.new_price == 13.5


# --- end-to-end dry run -------------------------------------------------------

def _make_store(name: str = "store1", markup_pct: float = 0.0) -> StoreConfig:
    return StoreConfig(
        name=name, domain="x.myshopify.com", token="t",
        location_id="gid://shopify/Location/1",
        markup_pct=markup_pct, in_stock_qty=25, enabled=True,
    )


def _seed_store_row(conn: sqlite3.Connection, name: str = "store1") -> None:
    conn.execute(
        """INSERT INTO stores (name, domain, location_id, markup_pct, in_stock_qty, enabled)
           VALUES (?, ?, ?, 0.0, 25, 1)""",
        (name, "x.myshopify.com", "gid://shopify/Location/1"),
    )
    conn.commit()


def test_dry_run_logs_creates_for_unknown_skus(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    conn = db_mod.connect(db_path)
    _seed_store_row(conn)

    fake_source = [
        {"handle": "h1", "title": "Prod 1", "body_html": "", "vendor": "", "product_type": "",
         "tags": [], "sku": "SKU-A", "variant_title": "default", "price": 10.0,
         "available": True, "images": []},
        {"handle": "h2", "title": "Prod 2", "body_html": "", "vendor": "", "product_type": "",
         "tags": [], "sku": "SKU-B", "variant_title": "default", "price": 5.0,
         "available": False, "images": []},
    ]
    monkeypatch.setattr(sync, "fetch_all_products", lambda *a, **k: fake_source)

    run_id = sync.run(
        conn=conn, source_url="ignored", stores=[_make_store()],
        api_version="2025-01", dry_run=True, trigger="manual",
    )

    rows = conn.execute(
        "SELECT source_sku, action FROM sync_items WHERE run_id = ? ORDER BY source_sku",
        (run_id,),
    ).fetchall()
    actions = {r["source_sku"]: r["action"] for r in rows}
    assert actions == {"SKU-A": sync.ACTION_CREATED, "SKU-B": sync.ACTION_CREATED}

    run_row = conn.execute("SELECT status, dry_run FROM sync_runs WHERE id = ?", (run_id,)).fetchone()
    assert run_row["status"] == "success"
    assert run_row["dry_run"] == 1


def test_second_run_skips_unchanged_skus(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    conn = db_mod.connect(db_path)
    _seed_store_row(conn)

    fake_source = [
        {"handle": "h1", "title": "Prod 1", "body_html": "", "vendor": "", "product_type": "",
         "tags": [], "sku": "SKU-A", "variant_title": "default", "price": 10.0,
         "available": True, "images": []},
    ]
    monkeypatch.setattr(sync, "fetch_all_products", lambda *a, **k: fake_source)

    sync.run(
        conn=conn, source_url="x", stores=[_make_store()],
        api_version="2025-01", dry_run=True, trigger="manual",
    )
    run2 = sync.run(
        conn=conn, source_url="x", stores=[_make_store()],
        api_version="2025-01", dry_run=True, trigger="manual",
    )

    rows = conn.execute(
        "SELECT action FROM sync_items WHERE run_id = ?", (run2,),
    ).fetchall()
    assert [r["action"] for r in rows] == [sync.ACTION_SKIPPED]


def test_disappeared_sku_marked_removed(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    conn = db_mod.connect(db_path)
    _seed_store_row(conn)

    full_source = [
        {"handle": "h1", "title": "Prod A", "body_html": "", "vendor": "", "product_type": "",
         "tags": [], "sku": "SKU-A", "variant_title": "default", "price": 10.0,
         "available": True, "images": []},
        {"handle": "h2", "title": "Prod B", "body_html": "", "vendor": "", "product_type": "",
         "tags": [], "sku": "SKU-B", "variant_title": "default", "price": 5.0,
         "available": True, "images": []},
    ]
    monkeypatch.setattr(sync, "fetch_all_products", lambda *a, **k: full_source)
    sync.run(
        conn=conn, source_url="x", stores=[_make_store()],
        api_version="2025-01", dry_run=True, trigger="manual",
    )

    # Now SKU-B disappears from source.
    monkeypatch.setattr(sync, "fetch_all_products", lambda *a, **k: full_source[:1])
    run2 = sync.run(
        conn=conn, source_url="x", stores=[_make_store()],
        api_version="2025-01", dry_run=True, trigger="manual",
    )

    rows = conn.execute(
        "SELECT source_sku, action FROM sync_items WHERE run_id = ? ORDER BY source_sku",
        (run2,),
    ).fetchall()
    actions = {r["source_sku"]: r["action"] for r in rows}
    assert actions == {
        "SKU-A": sync.ACTION_SKIPPED,
        "SKU-B": sync.ACTION_REMOVED,
    }
