import json
from pathlib import Path

from stocksync.scraper import normalize_payload, _normalize_product

FIXTURE = Path(__file__).parent / "fixtures" / "go4sports_page1.json"


def test_fixture_normalizes_to_one_row_per_variant():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    flat = normalize_payload(data["products"])
    # Fixture has 10 products / 24 variants, all with SKUs.
    assert len(flat) >= 10
    for row in flat:
        assert isinstance(row["sku"], str) and row["sku"]
        assert isinstance(row["price"], float)
        assert isinstance(row["available"], bool)
        assert isinstance(row["images"], list)
        assert isinstance(row["tags"], list)


def test_variant_without_sku_is_dropped():
    prod = {
        "id": 1, "title": "Demo", "handle": "demo", "body_html": "",
        "vendor": "X", "product_type": "Y", "tags": [],
        "variants": [
            {"sku": "GOOD-1", "price": "5.00", "available": True, "title": "v1"},
            {"sku": "",       "price": "5.00", "available": True, "title": "v2"},
            {"sku": None,     "price": "5.00", "available": True, "title": "v3"},
        ],
        "images": [],
    }
    flat = normalize_payload([prod])
    assert len(flat) == 1
    assert flat[0]["sku"] == "GOOD-1"


def test_price_string_is_parsed_to_float():
    prod = {
        "id": 1, "title": "X", "handle": "x", "body_html": "",
        "vendor": "", "product_type": "", "tags": [],
        "variants": [{"sku": "S1", "price": "12.34", "available": False, "title": "v"}],
        "images": [],
    }
    [row] = _normalize_product(prod)
    assert row["price"] == 12.34
    assert row["available"] is False


def test_tags_string_is_split():
    prod = {
        "id": 1, "title": "X", "handle": "x", "body_html": "",
        "vendor": "", "product_type": "",
        "tags": "alpha, beta , gamma",
        "variants": [{"sku": "S", "price": "1.00", "available": True}],
        "images": [],
    }
    [row] = _normalize_product(prod)
    assert row["tags"] == ["alpha", "beta", "gamma"]


def test_image_srcs_extracted():
    prod = {
        "id": 1, "title": "X", "handle": "x", "body_html": "",
        "vendor": "", "product_type": "", "tags": [],
        "variants": [{"sku": "S", "price": "1.00", "available": True}],
        "images": [{"src": "https://cdn/a.jpg"}, {"src": "https://cdn/b.jpg"}],
    }
    [row] = _normalize_product(prod)
    assert row["images"] == ["https://cdn/a.jpg", "https://cdn/b.jpg"]
