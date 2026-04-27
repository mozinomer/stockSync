"""Minimal Shopify GraphQL Admin API client.

Scope is intentionally narrow — only the operations the sync engine needs:

  * find_variant_by_sku
  * create_product (title, body_html, vendor, type, tags, images, single variant w/ SKU + price)
  * update_variant_price
  * update_inventory (sets on-hand qty at a given location)
  * update_product_content (title, body_html, optional images)

Rate limiting follows the Shopify GraphQL "calculated cost" model. Every
response includes ``extensions.cost.throttleStatus.currentlyAvailable`` and
``restoreRate``; when the bucket dips below ``MIN_BUCKET`` we sleep until
enough points are restored.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger(__name__)

MIN_BUCKET = 100  # cost points to keep in reserve


class ShopifyError(RuntimeError):
    """A GraphQL request returned ``errors`` or ``userErrors``."""


class ShopifyClient:
    def __init__(self, domain: str, token: str, api_version: str = "2025-01"):
        self.domain = domain
        self.endpoint = f"https://{domain}/admin/api/{api_version}/graphql.json"
        self._session = requests.Session()
        self._session.headers.update({
            "X-Shopify-Access-Token": token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    # --- low-level ----------------------------------------------------------

    def query(self, gql: str, variables: dict | None = None) -> dict[str, Any]:
        payload = {"query": gql, "variables": variables or {}}
        resp = self._session.post(self.endpoint, json=payload, timeout=60)

        if resp.status_code == 429:
            retry = float(resp.headers.get("Retry-After", "2"))
            log.warning("HTTP 429 from Shopify; sleeping %.1fs", retry)
            time.sleep(retry)
            return self.query(gql, variables)

        resp.raise_for_status()
        body = resp.json()

        if body.get("errors"):
            raise ShopifyError(f"GraphQL errors: {body['errors']}")

        self._respect_throttle(body.get("extensions", {}).get("cost"))
        return body.get("data", {}) or {}

    def _respect_throttle(self, cost: dict | None) -> None:
        if not cost:
            return
        ts = cost.get("throttleStatus") or {}
        available = ts.get("currentlyAvailable", MIN_BUCKET)
        restore = ts.get("restoreRate", 50.0) or 50.0
        if available < MIN_BUCKET:
            need = MIN_BUCKET - available
            sleep_for = need / restore
            log.info("throttle low (%.0f pts); sleeping %.2fs", available, sleep_for)
            time.sleep(sleep_for)

    # --- queries ------------------------------------------------------------

    def find_variant_by_sku(self, sku: str) -> dict | None:
        """Return the first variant matching ``sku`` or None."""
        gql = """
        query($q: String!) {
            productVariants(first: 1, query: $q) {
                edges { node {
                    id
                    sku
                    price
                    inventoryItem { id }
                    inventoryQuantity
                    product { id title }
                } }
            }
        }
        """
        # Shopify search syntax: sku:VALUE
        data = self.query(gql, {"q": f"sku:{sku}"})
        edges = (data.get("productVariants") or {}).get("edges") or []
        if not edges:
            return None
        node = edges[0]["node"]
        return {
            "variant_gid": node["id"],
            "product_gid": node["product"]["id"],
            "inventory_item_gid": (node.get("inventoryItem") or {}).get("id"),
            "price": float(node.get("price") or 0.0),
            "inventory_quantity": node.get("inventoryQuantity"),
            "title": node["product"]["title"],
        }

    # --- mutations ----------------------------------------------------------

    def create_product(
        self,
        *,
        title: str,
        body_html: str,
        vendor: str,
        product_type: str,
        tags: list[str],
        sku: str,
        price: float,
        image_urls: list[str],
    ) -> dict:
        """Create a product with one variant and return the new IDs.

        Uses the unified ``productCreate`` mutation (Admin API 2024-10+),
        which accepts a single variant inline via ``productOptions`` and
        ``productVariantsBulkCreate`` is no longer needed for the simple case.
        """
        gql = """
        mutation($product: ProductCreateInput!, $media: [CreateMediaInput!]) {
            productCreate(product: $product, media: $media) {
                product {
                    id
                    variants(first: 1) {
                        edges { node { id sku inventoryItem { id } } }
                    }
                }
                userErrors { field message }
            }
        }
        """
        product_input: dict = {
            "title": title,
            "descriptionHtml": body_html,
            "vendor": vendor,
            "productType": product_type,
            "tags": tags,
        }
        media = [
            {"originalSource": url, "mediaContentType": "IMAGE"}
            for url in image_urls
        ]
        data = self.query(gql, {"product": product_input, "media": media or None})
        result = data.get("productCreate") or {}
        if result.get("userErrors"):
            raise ShopifyError(f"productCreate userErrors: {result['userErrors']}")

        product = result["product"]
        variant_edge = (product["variants"]["edges"] or [None])[0]
        if variant_edge is None:
            raise ShopifyError("productCreate returned no variant")
        variant = variant_edge["node"]

        # Set the SKU + price on the auto-created default variant.
        self.update_variant(
            product_gid=product["id"],
            variant_gid=variant["id"],
            price=price,
            sku=sku,
        )

        return {
            "product_gid": product["id"],
            "variant_gid": variant["id"],
            "inventory_item_gid": (variant.get("inventoryItem") or {}).get("id"),
        }

    def update_variant(
        self,
        *,
        product_gid: str,
        variant_gid: str,
        price: float | None = None,
        sku: str | None = None,
    ) -> None:
        gql = """
        mutation($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
            productVariantsBulkUpdate(productId: $productId, variants: $variants) {
                userErrors { field message }
            }
        }
        """
        variant_input: dict = {"id": variant_gid}
        if price is not None:
            variant_input["price"] = f"{price:.2f}"
        if sku is not None:
            variant_input["inventoryItem"] = {"sku": sku}
        data = self.query(gql, {"productId": product_gid, "variants": [variant_input]})
        errs = (data.get("productVariantsBulkUpdate") or {}).get("userErrors") or []
        if errs:
            raise ShopifyError(f"productVariantsBulkUpdate userErrors: {errs}")

    def update_inventory(
        self, *, inventory_item_gid: str, location_id: str, quantity: int,
    ) -> None:
        gql = """
        mutation($input: InventorySetOnHandQuantitiesInput!) {
            inventorySetOnHandQuantities(input: $input) {
                userErrors { field message }
            }
        }
        """
        data = self.query(gql, {
            "input": {
                "reason": "correction",
                "setQuantities": [{
                    "inventoryItemId": inventory_item_gid,
                    "locationId": location_id,
                    "quantity": quantity,
                }],
            },
        })
        errs = (data.get("inventorySetOnHandQuantities") or {}).get("userErrors") or []
        if errs:
            raise ShopifyError(f"inventorySetOnHandQuantities userErrors: {errs}")

    def update_product_content(
        self,
        *,
        product_gid: str,
        title: str | None = None,
        body_html: str | None = None,
    ) -> None:
        gql = """
        mutation($product: ProductUpdateInput!) {
            productUpdate(product: $product) {
                userErrors { field message }
            }
        }
        """
        product_input: dict = {"id": product_gid}
        if title is not None:
            product_input["title"] = title
        if body_html is not None:
            product_input["descriptionHtml"] = body_html
        if len(product_input) == 1:
            return  # nothing to do
        data = self.query(gql, {"product": product_input})
        errs = (data.get("productUpdate") or {}).get("userErrors") or []
        if errs:
            raise ShopifyError(f"productUpdate userErrors: {errs}")

    def activate_inventory_at_location(
        self, *, inventory_item_gid: str, location_id: str,
    ) -> None:
        """Ensure the inventory item is stocked at the given location.

        New products created in store often default to a single fulfilment
        location. If the destination's configured location differs, we have
        to activate the item there before ``inventorySetOnHandQuantities``
        will accept it.
        """
        gql = """
        mutation($inventoryItemId: ID!, $locationId: ID!) {
            inventoryActivate(inventoryItemId: $inventoryItemId, locationId: $locationId) {
                userErrors { field message }
            }
        }
        """
        data = self.query(gql, {
            "inventoryItemId": inventory_item_gid,
            "locationId": location_id,
        })
        errs = (data.get("inventoryActivate") or {}).get("userErrors") or []
        # "already activated" is fine; bubble anything else.
        for e in errs:
            msg = (e.get("message") or "").lower()
            if "already" not in msg:
                raise ShopifyError(f"inventoryActivate userErrors: {errs}")
