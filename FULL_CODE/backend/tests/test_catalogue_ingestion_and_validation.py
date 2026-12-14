"""Tests for catalogue ingestion, CSV/JSONL equivalence, validation, types, and missing semantics."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.exceptions import DatasetValidationError
from app.schemas.catalogue import (
    AttributeValueState,
    CatalogueProduct,
    StockStatus,
)
from app.services.catalogue_loader import CatalogueLoader
from app.services.catalogue_validator import CatalogueValidator


def test_official_catalogue_csv_and_jsonl_ingestion_and_equivalence(official_data_dir: Path) -> None:
    loader = CatalogueLoader()
    csv_products = loader.load_csv(official_data_dir / "catalogue.csv")
    jsonl_products = loader.load_jsonl(official_data_dir / "catalogue.jsonl")

    assert len(csv_products) == 5000
    assert len(jsonl_products) == 5000

    equiv = loader.compare_csv_and_jsonl(csv_products, jsonl_products)
    assert equiv.is_equivalent is True
    assert equiv.order_matches is True
    assert equiv.differences == []
    assert equiv.only_in_csv == []
    assert equiv.only_in_jsonl == []


def test_equivalence_detects_type_and_value_discrepancies() -> None:
    loader = CatalogueLoader()
    base = {
        "product_id": "SKU-TEST0001",
        "title": "Threadcraft TerraDash Cotton Tee - Blue",
        "brand": "Threadcraft",
        "category": "Apparel",
        "sub_category": "T-Shirts",
        "description": "Test shirt.",
        "price_inr": 499,
        "mrp_inr": 699,
        "stock_status": "in_stock",
        "rating": 4.2,
        "review_count": 10,
    }
    p_bool = CatalogueProduct.model_validate({**base, "attributes": {"hooded": True}})
    p_int = CatalogueProduct.model_validate({**base, "attributes": {"hooded": 1}})

    report = loader.compare_csv_and_jsonl([p_bool], [p_int])
    assert report.is_equivalent is False
    assert len(report.differences) == 1
    assert report.differences[0].issue_type == "attributes_mismatch"


def test_catalogue_validation_uniqueness_and_duplicate_title_preservation(official_data_dir: Path) -> None:
    loader = CatalogueLoader()
    validator = CatalogueValidator()
    products = loader.load_csv(official_data_dir / "catalogue.csv")
    report = validator.validate(products)

    assert report.is_valid is True
    assert report.total_records == 5000
    assert report.unique_product_ids == 5000
    assert report.errors == []
    assert report.missing_rating_count == 366
    assert report.zero_review_count == 366
    assert report.unrated_with_nonzero_reviews == []
    assert report.rated_with_zero_reviews == []

    # Duplicate titles must be preserved as distinct SKUs, never merged
    assert report.duplicate_title_group_count == 25
    assert report.duplicate_title_product_count == 50


def test_duplicate_product_id_rejected_on_csv_load(tmp_path: Path) -> None:
    csv_content = (
        "product_id,title,brand,category,sub_category,description,attributes,price_inr,mrp_inr,stock_status,rating,review_count\n"
        'SKU-DUP1,Threadcraft TerraDash Tee - Blue,Threadcraft,Apparel,T-Shirts,Desc,"{""colour"": ""blue""}",299,399,in_stock,4.0,12\n'
        'SKU-DUP1,Threadcraft TerraDash Tee - Red,Threadcraft,Apparel,T-Shirts,Desc,"{""colour"": ""red""}",299,399,in_stock,4.0,12\n'
    )
    bad_csv = tmp_path / "dup.csv"
    bad_csv.write_text(csv_content, encoding="utf-8")

    with pytest.raises(DatasetValidationError, match="Duplicate product_id"):
        CatalogueLoader().load_csv(bad_csv)


def test_attribute_type_preservation_and_missing_vs_false_semantics() -> None:
    product = CatalogueProduct.model_validate(
        {
            "product_id": "SKU-TYPES001",
            "title": "Kitchora QuillAir Fryer - Black",
            "brand": "Kitchora",
            "category": "Small Appliances",
            "sub_category": "Air Fryers",
            "description": "Synthetic test product.",
            "attributes": {
                "auto_shutoff": True,
                "dishwasher_safe": False,
                "explicit_null": None,
                "numeric_zero": 0,
                "capacity_l": 5.5,
                "wattage_w": 1500,
                "empty_list": [],
                "sizes": ["S", "M"],
                "empty_str": "",
                "colour": "black",
            },
            "price_inr": 2499,
            "mrp_inr": 3499,
            "stock_status": "low_stock",
            "rating": None,
            "review_count": 0,
        }
    )

    assert product.attributes["auto_shutoff"] is True
    assert type(product.attributes["auto_shutoff"]) is bool
    assert product.attributes["dishwasher_safe"] is False
    assert type(product.attributes["dishwasher_safe"]) is bool
    assert type(product.attributes["numeric_zero"]) is int
    assert type(product.attributes["capacity_l"]) is float
    assert type(product.attributes["wattage_w"]) is int
    assert product.attributes["sizes"] == ["S", "M"]

    # Missing rating is None, never coerced to 0.0
    assert product.rating is None
    assert product.is_rated is False

    # Missing attribute != False != Null != 0 != []
    missing_insp = product.inspect_attribute("water_resistant")
    assert missing_insp.state == AttributeValueState.MISSING
    assert missing_insp.is_known is False
    assert missing_insp.is_explicit_false is False

    null_insp = product.inspect_attribute("explicit_null")
    assert null_insp.state == AttributeValueState.NULL
    assert null_insp.is_known is False
    assert null_insp.is_explicit_false is False

    false_insp = product.inspect_attribute("dishwasher_safe")
    assert false_insp.state == AttributeValueState.BOOLEAN_FALSE
    assert false_insp.is_known is True
    assert false_insp.is_explicit_false is True

    true_insp = product.inspect_attribute("auto_shutoff")
    assert true_insp.state == AttributeValueState.BOOLEAN_TRUE

    zero_insp = product.inspect_attribute("numeric_zero")
    assert zero_insp.state == AttributeValueState.NUMERIC_ZERO
    assert zero_insp.is_explicit_false is False

    empty_list_insp = product.inspect_attribute("empty_list")
    assert empty_list_insp.state == AttributeValueState.EMPTY_LIST

    known_str_insp = product.inspect_attribute("colour")
    assert known_str_insp.state == AttributeValueState.KNOWN_STRING

    # Policy 3.1 special exception: missing warranty_months => no brand warranty, must cite "3.1"
    warranty = product.resolve_warranty()
    assert warranty.has_brand_warranty is False
    assert warranty.warranty_months is None
    assert warranty.inferred_from_policy is True
    assert warranty.required_policy_citation == "3.1"

    product_with_warranty = product.model_copy(
        update={"attributes": {**product.attributes, "warranty_months": 24}}
    )
    w_present = product_with_warranty.resolve_warranty()
    assert w_present.has_brand_warranty is True
    assert w_present.warranty_months == 24
    assert w_present.inferred_from_policy is False
    assert w_present.required_policy_citation is None


def test_stock_status_and_price_mrp_validation() -> None:
    assert StockStatus.IN_STOCK.is_orderable is True
    assert StockStatus.LOW_STOCK.is_orderable is True
    assert StockStatus.OUT_OF_STOCK.is_orderable is False

    base = {
        "product_id": "SKU-VAL00001",
        "title": "Runvex GlideOne Running Shoes - Blue",
        "brand": "Runvex",
        "category": "Footwear",
        "sub_category": "Running Shoes",
        "description": "Shoes.",
        "attributes": {"colour": "blue"},
        "price_inr": 999,
        "mrp_inr": 1299,
        "stock_status": "in_stock",
        "rating": 4.5,
        "review_count": 20,
    }

    # Invalid stock status
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "stock_status": "backorder"})

    # MRP < selling price
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "price_inr": 1500, "mrp_inr": 1299})

    # Non-positive price
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "price_inr": 0})

    # Boolean masquerading as price
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "price_inr": True})

    # Out-of-bounds rating
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "rating": 0.0})
    with pytest.raises(ValidationError):
        CatalogueProduct.model_validate({**base, "rating": 5.5})


def test_official_source_files_unchanged(
    official_data_dir: Path,
    official_source_checksums: dict[str, str],
) -> None:
    for fname, expected_sha in official_source_checksums.items():
        actual = hashlib.sha256((official_data_dir / fname).read_bytes()).hexdigest()
        assert actual == expected_sha, f"Official dataset file {fname} was modified!"
