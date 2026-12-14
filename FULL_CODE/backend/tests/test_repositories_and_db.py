"""Tests for SQLite integrity, read-only enforcement, exact colour/material, and budget boundaries."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.core.exceptions import InvalidFilterError
from app.database.connection import sqlite_session
from app.repositories.product_repository import AttributeFilter, ProductRepository


def test_sqlite_database_integrity_and_readonly_protection(isolated_official_db: Path) -> None:
    with sqlite_session(isolated_official_db, readonly=True) as conn:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_enabled == 1
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        assert integrity == "ok"
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        assert fk_errors == []

        # Customer-facing read-only connection must forbid writes at the SQLite engine level
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM products WHERE product_id = 'SKU-002OFXUN'")


def test_exact_product_lookup_and_duplicate_title_preservation(isolated_official_db: Path) -> None:
    repo = ProductRepository(isolated_official_db)

    product = repo.get_by_id("SKU-002OFXUN")
    assert product is not None
    assert product.product_id == "SKU-002OFXUN"
    assert product.brand == "Threadcraft"
    assert product.price_inr == 239
    assert product.mrp_inr == 349
    assert product.discount_inr == 110
    assert product.attributes["sizes"] == ["2-3Y", "4-5Y", "6-7Y", "8-9Y", "10-11Y"]

    assert repo.get_by_id("SKU-DOES-NOT-EXIST") is None

    # Duplicate title variants must both be returned and never merged
    variants = repo.search_by_exact_title("Glowveda GlideGo Cherry Lip Balm 4.5 g")
    assert len(variants) == 2
    by_id = {v.product_id: v for v in variants}
    assert set(by_id) == {"SKU-03TFZ2E5", "SKU-VE054I60"}
    assert by_id["SKU-03TFZ2E5"].attributes["pack_of"] == 2
    assert by_id["SKU-VE054I60"].attributes["pack_of"] == 1
    assert by_id["SKU-03TFZ2E5"].price_inr != by_id["SKU-VE054I60"].price_inr


def test_exact_colour_and_material_and_missing_vs_false_filtering(isolated_official_db: Path) -> None:
    repo = ProductRepository(isolated_official_db)

    # Blue must NOT match navy or teal
    blue_items, blue_total = repo.list_products(
        limit=200,
        attribute_filters={"colour": "blue"},
    )
    assert blue_total > 0
    assert all(p.attributes.get("colour", "").lower() == "blue" for p in blue_items)

    navy_items, navy_total = repo.list_products(
        limit=200,
        attribute_filters={"colour": "navy"},
    )
    assert navy_total > 0
    assert {p.product_id for p in blue_items}.isdisjoint({p.product_id for p in navy_items})

    # Cotton must NOT match cotton blend
    cotton_items, cotton_total = repo.list_products(
        limit=200,
        category="Apparel",
        attribute_filters={"material": "cotton"},
    )
    assert cotton_total > 0
    assert all(p.attributes.get("material", "").lower() == "cotton" for p in cotton_items)

    blend_items, blend_total = repo.list_products(
        limit=200,
        category="Apparel",
        attribute_filters={"material": "cotton blend"},
    )
    assert blend_total > 0
    assert {p.product_id for p in cotton_items}.isdisjoint({p.product_id for p in blend_items})

    # Explicit boolean False must NOT match products where attribute is missing
    explicit_false_items, false_total = repo.list_products(
        limit=200,
        attribute_filters={"water_resistant": False},
    )
    assert false_total > 0
    for item in explicit_false_items:
        assert "water_resistant" in item.attributes
        assert item.attributes["water_resistant"] is False


def test_strict_versus_inclusive_budget_filtering(isolated_official_db: Path) -> None:
    repo = ProductRepository(isolated_official_db)

    # Pick an exact price known to exist in catalogue (₹499)
    exact_499, count_499 = repo.list_products(
        limit=50,
        min_price=499,
        max_price=499,
        min_price_inclusive=True,
        max_price_inclusive=True,
    )
    assert count_499 > 0
    assert all(p.price_inr == 499 for p in exact_499)

    # Inclusive <= 499 includes ₹499; strict < 499 excludes ₹499
    _, count_lte_499 = repo.list_products(limit=10, max_price=499, max_price_inclusive=True)
    strict_under_499, count_lt_499 = repo.list_products(
        limit=200,
        max_price=499,
        max_price_inclusive=False,
        sort_by="price_inr",
        sort_dir="desc",
    )
    assert count_lte_499 == count_lt_499 + count_499
    assert all(p.price_inr < 499 for p in strict_under_499)

    # Inclusive >= 499 includes ₹499; strict > 499 excludes ₹499
    _, count_gte_499 = repo.list_products(limit=10, min_price=499, min_price_inclusive=True)
    strict_above_499, count_gt_499 = repo.list_products(
        limit=200,
        min_price=499,
        min_price_inclusive=False,
        sort_by="price_inr",
        sort_dir="asc",
    )
    assert count_gte_499 == count_gt_499 + count_499
    assert all(p.price_inr > 499 for p in strict_above_499)

    # Equal bounds with strict side must raise InvalidFilterError
    with pytest.raises(InvalidFilterError):
        repo.list_products(min_price=499, max_price=499, max_price_inclusive=False)


def test_superlatives_stock_awareness_and_product_line_retrieval(isolated_official_db: Path) -> None:
    repo = ProductRepository(isolated_official_db)

    # Cheapest king cotton bedsheet overall vs orderable-only (matches dev truth Q-XQWWSYGH nuance)
    overall_cheapest = repo.get_cheapest(
        limit=1,
        sub_category="Bedsheets",
        attribute_filters={"bed_size": "king", "material": "cotton"},
    )
    assert overall_cheapest[0].product_id == "SKU-FB69JX78"
    assert overall_cheapest[0].stock_status.value == "out_of_stock"

    orderable_cheapest = repo.get_cheapest(
        limit=1,
        sub_category="Bedsheets",
        orderable_only=True,
        attribute_filters={"bed_size": "king", "material": "cotton"},
    )
    assert orderable_cheapest[0].product_id == "SKU-IXMRJ2KH"
    assert orderable_cheapest[0].price_inr == 759
    assert orderable_cheapest[0].is_orderable is True

    costliest = repo.get_most_expensive(limit=3, category="Small Appliances")
    assert len(costliest) == 3
    assert costliest[0].price_inr >= costliest[1].price_inr >= costliest[2].price_inr

    # Product line lookup across brands ('Chandni' kurtis = 10 variants)
    chandni_kurtis = repo.get_by_product_line("Chandni", sub_category="Kurtis")
    assert len(chandni_kurtis) == 10

    # List attribute membership ('sizes' contains '8-9Y')
    kids_items, kids_total = repo.list_products(
        limit=50,
        attribute_filters=[AttributeFilter(key="sizes", op="contains", value="8-9Y")],
    )
    assert kids_total > 0
    assert all("8-9Y" in p.attributes.get("sizes", []) for p in kids_items)
