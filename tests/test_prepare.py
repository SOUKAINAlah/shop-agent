"""Tests des fonctions pures de nettoyage."""
import math

from shopagent.data.prepare import (
    build_search_text,
    clean_categories,
    clean_text,
    parse_price,
    pick_category,
)


def test_parse_price_valid():
    assert parse_price(24.95) == 24.95
    assert parse_price(10) == 10.0
    assert parse_price("$12.50") == 12.5
    assert parse_price("$1,000") == 1000.0  # la virgule des milliers est gérée


def test_parse_price_invalid():
    assert parse_price(None) is None
    assert parse_price(0) is None
    assert parse_price(0.99) is None  # sous le minimum
    assert parse_price(-5) is None
    assert parse_price(1000.01) is None  # aberrant
    assert parse_price(math.nan) is None
    assert parse_price("abc") is None
    assert parse_price("10 - 20") is None
    assert parse_price(True) is None


def test_parse_price_bounds_inclusive():
    assert parse_price(1) == 1.0
    assert parse_price(1000) == 1000.0
    assert parse_price(1299.99, hi=2000) == 1299.99


def test_clean_text_html_and_spaces():
    assert clean_text("<p>Hello</p>  <b>world</b>\n\n!") == "Hello world !"
    assert clean_text("Tom &amp; Jerry") == "Tom & Jerry"
    assert clean_text("  a \t b  ") == "a b"


def test_clean_text_keeps_non_tags_and_handles_non_str():
    assert clean_text("Power < 0.4W and > 2W") == "Power < 0.4W and > 2W"
    assert clean_text(None) == ""
    assert clean_text(42) == ""


def test_clean_categories_removes_promo_and_empty():
    raw = ["Sports & Outdoors", "Sports", "Spring into Sports | Amazon.com",
           "Fan Shop Spend More, Save More Deal", "  ", "Golf  Clubs "]
    assert clean_categories(raw) == ["Sports & Outdoors", "Sports", "Golf Clubs"]
    assert clean_categories(None) == []


def test_pick_category_levels():
    assert pick_category(["A", "B", "C", "D"]) == "C"
    assert pick_category(["A", "B"]) == "B"
    assert pick_category(["A"]) is None
    assert pick_category([]) is None


def test_build_search_text_limits():
    feats = [f"f{i}" for i in range(8)]
    text = build_search_text("Title", "A > B", feats, "d" * 500)
    assert "f4" in text and "f5" not in text
    assert text.count("d") == 300
    assert text.startswith("Title. A > B")
