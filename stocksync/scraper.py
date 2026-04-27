"""Scrape the Go 4 Sports public ``/products.json`` endpoint.

Public Shopify ``products.json`` responses look like:

    {"products": [
        {
            "id": 123, "title": "...", "handle": "...", "body_html": "...",
            "vendor": "...", "product_type": "...", "tags": [...],
            "variants": [
                {"id": 9, "sku": "ABC", "price": "10.00", "available": true, ...}
            ],
            "images": [{"src": "https://cdn.shopify.com/..."}, ...]
        },
        ...
    ]}

We paginate ``?page=N&limit=250`` until the API returns an empty list.
Each variant becomes one row in the returned list, so the sync engine can
match by SKU directly without re-flattening. Variants without a SKU are
dropped (we have no reliable way to match them to a destination).
"""
from __future__ import annotations

import logging
from typing import Iterable

import requests

log = logging.getLogger(__name__)

PAGE_LIMIT = 250
REQUEST_TIMEOUT_SEC = 30


def fetch_all_products(
    source_url: str,
    *,
    session: requests.Session | None = None,
    page_limit: int = PAGE_LIMIT,
    max_pages: int = 200,
) -> list[dict]:
    """Return a flat list of normalized variants across every page.

    ``max_pages`` is a safety cap — the source has well under 200 pages at
    250/page, so hitting it implies a pagination bug.
    """
    sess = session or requests.Session()
    flat: list[dict] = []
    seen_skus: set[str] = set()
    skipped_no_sku = 0

    for page in range(1, max_pages + 1):
        resp = sess.get(
            source_url,
            params={"page": page, "limit": page_limit},
            timeout=REQUEST_TIMEOUT_SEC,
        )
        resp.raise_for_status()
        products = resp.json().get("products", [])
        if not products:
            break

        for prod in products:
            for normalized in _normalize_product(prod):
                sku = normalized["sku"]
                if not sku:
                    skipped_no_sku += 1
                    continue
                if sku in seen_skus:
                    # Source occasionally lists the same SKU under different
                    # products; first occurrence wins.
                    continue
                seen_skus.add(sku)
                flat.append(normalized)

        log.info("scraped page %d: %d products (running total %d variants)",
                 page, len(products), len(flat))

    if skipped_no_sku:
        log.warning("skipped %d variants with empty SKU", skipped_no_sku)
    return flat


def normalize_payload(products: Iterable[dict]) -> list[dict]:
    """Normalize an in-memory list of products (used by tests with fixtures)."""
    flat: list[dict] = []
    for prod in products:
        flat.extend(_normalize_product(prod))
    return [v for v in flat if v["sku"]]


def _normalize_product(prod: dict) -> list[dict]:
    images = [img.get("src") for img in prod.get("images", []) if img.get("src")]
    title = prod.get("title", "")
    body_html = prod.get("body_html") or ""
    handle = prod.get("handle", "")
    vendor = prod.get("vendor", "")
    product_type = prod.get("product_type", "")
    tags = prod.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]

    out: list[dict] = []
    for var in prod.get("variants", []):
        try:
            price = float(var.get("price") or 0.0)
        except (TypeError, ValueError):
            price = 0.0
        out.append({
            "handle": handle,
            "title": title,
            "body_html": body_html,
            "vendor": vendor,
            "product_type": product_type,
            "tags": list(tags),
            "sku": (var.get("sku") or "").strip(),
            "variant_title": var.get("title", ""),
            "price": price,
            "available": bool(var.get("available")),
            "images": images,
        })
    return out
