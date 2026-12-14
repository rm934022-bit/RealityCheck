"""Tests for repeatable data preparation, atomic failure safety, and FastAPI endpoints."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import DatasetValidationError
from app.main import create_app
from app.repositories.product_repository import ProductRepository
from app.services.data_preparation import DataPreparationPipeline


def test_repeatable_data_preparation_and_atomic_rollback_on_failure(tmp_path: Path) -> None:
    mini_data = tmp_path / "mini_data"
    mini_data.mkdir()

    csv_text = (
        "product_id,title,brand,category,sub_category,description,attributes,price_inr,mrp_inr,stock_status,rating,review_count\n"
        'SKU-MINI0001,Threadcraft TerraDash Cotton Tee - Blue,Threadcraft,Apparel,T-Shirts,Tee desc,"{""colour"": ""blue"", ""material"": ""cotton""}",299,399,in_stock,4.2,15\n'
        'SKU-MINI0002,Pavana ZephyrFusion 200 Toaster - White,Pavana,Small Appliances,Toasters,Toaster desc,"{""wattage_w"": 750, ""warranty_months"": 24}",1499,1499,low_stock,,0\n'
    )
    jsonl_text = (
        '{"product_id": "SKU-MINI0001", "title": "Threadcraft TerraDash Cotton Tee - Blue", "brand": "Threadcraft", "category": "Apparel", "sub_category": "T-Shirts", "description": "Tee desc", "attributes": {"colour": "blue", "material": "cotton"}, "price_inr": 299, "mrp_inr": 399, "stock_status": "in_stock", "rating": 4.2, "review_count": 15}\n'
        '{"product_id": "SKU-MINI0002", "title": "Pavana ZephyrFusion 200 Toaster - White", "brand": "Pavana", "category": "Small Appliances", "sub_category": "Toasters", "description": "Toaster desc", "attributes": {"wattage_w": 750, "warranty_months": 24}, "price_inr": 1499, "mrp_inr": 1499, "stock_status": "low_stock", "rating": null, "review_count": 0}\n'
    )
    policy_text = (
        "# Saffron Retail Group — Online Store Policies\n\n"
        "Policy version effective **1 October 2026**.\n\n"
        "## 1. Returns and Refunds\n\n"
        "### 1.1 Return window\n"
        "Most products can be returned within **30 days of delivery**.\n"
    )
    q_text = "question_id,conversation_id,turn,question_text\nQ-1,C-1,1,blue tee price\n"

    (mini_data / "catalogue.csv").write_text(csv_text, encoding="utf-8")
    (mini_data / "catalogue.jsonl").write_text(jsonl_text, encoding="utf-8")
    (mini_data / "policy.md").write_text(policy_text, encoding="utf-8")
    (mini_data / "questions_dev.csv").write_text(q_text, encoding="utf-8")
    (mini_data / "questions_test.csv").write_text(q_text, encoding="utf-8")

    db_path = tmp_path / "storage" / "mini.db"
    reports_dir = tmp_path / "reports"
    pipeline = DataPreparationPipeline(
        data_dir=mini_data,
        db_path=db_path,
        reports_dir=reports_dir,
    )

    # First run
    s1 = pipeline.run()
    assert s1.product_count == 2
    assert db_path.is_file()

    # Second run must be idempotent and never duplicate records
    s2 = pipeline.run()
    assert s2.product_count == 2
    _, total = ProductRepository(db_path).list_products(limit=10)
    assert total == 2

    # Corrupt a copy of mini_data and verify failed run neither activates an incomplete DB nor corrupts existing DB
    corrupt_data = tmp_path / "corrupt_data"
    shutil.copytree(mini_data, corrupt_data)
    (corrupt_data / "catalogue.jsonl").write_text('{"bad": "record"}\n', encoding="utf-8")

    fresh_target_db = tmp_path / "storage" / "should_not_exist.db"
    bad_pipeline = DataPreparationPipeline(
        data_dir=corrupt_data,
        db_path=fresh_target_db,
        reports_dir=reports_dir,
    )
    with pytest.raises(DatasetValidationError):
        bad_pipeline.run()
    assert not fresh_target_db.exists()

    existing_bad_pipeline = DataPreparationPipeline(
        data_dir=corrupt_data,
        db_path=db_path,
        reports_dir=reports_dir,
    )
    with pytest.raises(DatasetValidationError):
        existing_bad_pipeline.run()
    _, still_total = ProductRepository(db_path).list_products(limit=10)
    assert still_total == 2


def test_fastapi_endpoints_pagination_filters_and_errors(
    isolated_settings: Settings,
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(isolated_settings))

    # 1. Health & Ready
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_ready = client.get("/api/v1/ready")
    assert r_ready.status_code == 200
    ready_body = r_ready.json()
    assert ready_body["database_ready"] is True
    assert ready_body["product_count"] == 5000
    assert ready_body["policy_section_count"] == 38

    # Ready returns 503 structured error when DB is absent
    unready_settings = isolated_settings.model_copy(update={"db_path": tmp_path / "missing.db"})
    unready_client = TestClient(create_app(unready_settings))
    r_unready = unready_client.get("/api/v1/ready")
    assert r_unready.status_code == 503
    assert r_unready.json()["error"]["code"] == "DATABASE_NOT_READY"

    # 2. Products pagination & bounded max_page_size
    r_page1 = client.get("/api/v1/products", params={"limit": 10, "offset": 0, "category": "Apparel"})
    assert r_page1.status_code == 200
    body1 = r_page1.json()
    assert body1["pagination"] == {"total": 900, "limit": 10, "offset": 0, "has_more": True}
    assert len(body1["items"]) == 10

    r_page2 = client.get("/api/v1/products", params={"limit": 10, "offset": 10, "category": "Apparel"})
    assert r_page2.status_code == 200
    ids1 = {x["product_id"] for x in body1["items"]}
    ids2 = {x["product_id"] for x in r_page2.json()["items"]}
    assert ids1.isdisjoint(ids2)

    r_too_large = client.get("/api/v1/products", params={"limit": 500})
    assert r_too_large.status_code == 400
    assert r_too_large.json()["error"]["code"] == "INVALID_FILTER"

    # 3. Exact attribute & price filters + SQL injection resistance
    r_filtered = client.get(
        "/api/v1/products",
        params={
            "category": "Apparel",
            "colour": "blue",
            "material": "cotton",
            "max_price": 600,
            "max_price_inclusive": False,
            "orderable_only": True,
        },
    )
    assert r_filtered.status_code == 200
    for item in r_filtered.json()["items"]:
        assert item["attributes"]["colour"] == "blue"
        assert item["attributes"]["material"] == "cotton"
        assert item["price_inr"] < 600
        assert item["is_orderable"] is True

    r_sqli = client.get("/api/v1/products", params={"brand": "' OR '1'='1"})
    assert r_sqli.status_code == 200
    assert r_sqli.json()["pagination"]["total"] == 0

    # 4. Exact product lookup & 404
    r_sku = client.get("/api/v1/products/SKU-LIF2LAV2")
    assert r_sku.status_code == 200
    assert r_sku.json()["price_inr"] == 249

    r_404 = client.get("/api/v1/products/SKU-UNKNOWN999")
    assert r_404.status_code == 404
    assert r_404.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    # 5. Categories
    r_cats = client.get("/api/v1/categories")
    assert r_cats.status_code == 200
    cats_body = r_cats.json()
    assert cats_body["total_categories"] == 10
    assert cats_body["total_sub_categories"] == 91
    assert cats_body["total_products"] == 5000

    # 6. Policies & exact policy section lookup
    r_pols = client.get("/api/v1/policies")
    assert r_pols.status_code == 200
    assert r_pols.json()["parent_section_count"] == 8
    assert r_pols.json()["subsection_count"] == 30

    r_sec = client.get("/api/v1/policies/6.2")
    assert r_sec.status_code == 200
    assert r_sec.json()["section_id"] == "6.2"
    assert r_sec.json()["parent_section_id"] == "6"

    r_pol_404 = client.get("/api/v1/policies/9.9")
    assert r_pol_404.status_code == 404
    assert r_pol_404.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
