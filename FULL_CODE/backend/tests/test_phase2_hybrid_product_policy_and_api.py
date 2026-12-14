"""Phase 2 regression tests for budgets, stock, superlatives, comparisons, policies, and APIs."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.retrieval import RetrievalService
from app.retrieval.contracts import (
    PolicyRetrievalQuery,
    ProductConstraints,
    RetrievalQuery,
    SuperlativeSpec,
)
from app.schemas.catalogue import StockStatus


def _build_test_retrieval_service(isolated_official_db: Path) -> RetrievalService:
    full_code_dir = Path(__file__).resolve().parents[2]
    return RetrievalService(
        db_path=isolated_official_db,
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
        embedding_model_name="all-MiniLM-L6-v2",
    )


def test_budget_boundaries_stock_semantics_and_superlatives(isolated_official_db: Path) -> None:
    svc = _build_test_retrieval_service(isolated_official_db)

    # Strict (< 599) vs Inclusive (<= 599) on 65W Chargers (where cheapest 65W chargers cost ₹599)
    res_inc = svc.retrieve_products(
        RetrievalQuery(
            query="65W charger",
            limit=10,
            constraints=ProductConstraints(max_price_inr=599, max_price_inclusive=True),
        )
    )
    assert res_inc.eligible_candidate_count > 0
    assert all(c.product.price_inr <= 599 for c in res_inc.ranked_candidates)

    res_strict = svc.retrieve_products(
        RetrievalQuery(
            query="65W charger",
            limit=10,
            constraints=ProductConstraints(max_price_inr=599, max_price_inclusive=False),
        )
    )
    assert res_strict.eligible_candidate_count == 0
    assert res_strict.ranked_candidates == []

    # Stock semantics: mandatory availability excludes out_of_stock but keeps low_stock;
    # factual stock lookup ('stock me hai?') does NOT exclude out_of_stock!
    factual_lookup = svc.retrieve_products(
        RetrievalQuery(query="Pagecraft BlazePro 10 pack fountain pen stock me hai?", limit=5)
    )
    assert factual_lookup.applied_constraints.orderable_only is False
    assert factual_lookup.ranked_candidates[0].product.stock_status == StockStatus.OUT_OF_STOCK

    available_superlative = svc.retrieve_products(
        RetrievalQuery(query="cheapest king size cotton bedsheet jo stock me ho", limit=5)
    )
    assert available_superlative.applied_constraints.orderable_only is True
    assert available_superlative.ranked_candidates[0].product_id == "SKU-IXMRJ2KH"
    assert available_superlative.ranked_candidates[0].product.is_orderable is True

    # Most expensive, highest rated (excluding null ratings), and largest numeric attribute
    costliest = svc.retrieve_products(
        RetrievalQuery(
            query="trolley bag",
            limit=5,
            constraints=ProductConstraints(sub_category="Trolley Bags"),
            superlative=SuperlativeSpec(kind="most_expensive"),
        )
    )
    prices = [c.product.price_inr for c in costliest.ranked_candidates]
    assert prices == sorted(prices, reverse=True)
    assert len(costliest.superlative_tie_product_ids) >= 1

    top_rated = svc.retrieve_products(
        RetrievalQuery(
            query="air fryer",
            limit=5,
            constraints=ProductConstraints(sub_category="Air Fryers"),
            superlative=SuperlativeSpec(kind="highest_rated"),
        )
    )
    assert all(c.product.rating is not None for c in top_rated.ranked_candidates)

    # Missing attribute superlative must return empty rather than inventing rankings
    missing_sup = svc.retrieve_products(
        RetrievalQuery(
            query="kurtis",
            limit=5,
            auto_extract_constraints=False,
            constraints=ProductConstraints(sub_category="Kurtis"),
            superlative=SuperlativeSpec(kind="largest_attribute", attribute_key="wattage_w"),
        )
    )
    assert missing_sup.ranked_candidates == []


def test_independent_comparison_targets_preserve_both_sides(isolated_official_db: Path) -> None:
    svc = _build_test_retrieval_service(isolated_official_db)

    res = svc.retrieve_products(
        RetrievalQuery(
            query="Wavefin RippleLoop blue or black wireless earbuds",
            limit=10,
        )
    )
    assert len(res.comparison_targets) == 2
    labels = [t.target_label for t in res.comparison_targets]
    assert "colour=blue" in labels and "colour=black" in labels


def test_unsupported_categories_and_irrelevant_description_protection(
    isolated_official_db: Path,
) -> None:
    svc = _build_test_retrieval_service(isolated_official_db)

    # Kettle descriptions mention 'instant noodles', but noodles are unsupported groceries!
    noodles_res = svc.retrieve_products(RetrievalQuery(query="instant noodles packet", limit=5))
    assert noodles_res.category_gate.status == "unsupported_type"
    assert noodles_res.ranked_candidates == []

    # Smartphones, medicines, jewellery, vehicles -> unsupported_type
    for unsupported_q in ("iphone 16 pro", "paracetamol medicine", "gold necklace", "scooter price"):
        u_res = svc.retrieve_products(RetrievalQuery(query=unsupported_q, limit=5))
        assert u_res.category_gate.status == "unsupported_type"
        assert u_res.ranked_candidates == []

    # Valid accessories sharing words with unsupported items MUST pass category gating!
    sleeve_res = svc.retrieve_products(RetrievalQuery(query="15.6 inch laptop sleeve", limit=5))
    assert sleeve_res.category_gate.status == "recognized_category"
    assert sleeve_res.category_gate.matched_sub_categories == ["Laptop Sleeves"]
    assert len(sleeve_res.ranked_candidates) > 0

    stand_res = svc.retrieve_products(RetrievalQuery(query="aluminium mobile stand", limit=5))
    assert stand_res.category_gate.status == "recognized_category"
    assert stand_res.category_gate.matched_sub_categories == ["Mobile Stands"]
    assert len(stand_res.ranked_candidates) > 0


def test_policy_subsection_distinctions_and_cross_references(isolated_official_db: Path) -> None:
    svc = _build_test_retrieval_service(isolated_official_db)

    cases = [
        ("how many days is the return window", "1.1"),
        ("is there any restocking fee on returns", "1.2"),
        ("can I exchange a shirt for a bigger size", "1.6"),
        ("opened shampoo bottle seal return possible?", "6.1"),
        ("wireless earbuds hygiene seal broken can I return", "6.2"),
        ("used beard trimmer return policy", "6.3"),
        ("order minimum for free delivery charges", "2.1"),
        ("how many days for delivery to non-metro city", "2.2"),
        ("do you ship internationally outside India", "2.3"),
        ("which products carry a brand warranty", "3.1"),
        ("how to file a warranty claim for defective toaster", "3.4"),
        ("order already dispatched can I cancel now", "5.2"),
        ("cancel order before dispatch", "5.1"),
        ("cash on delivery maximum order value limit", "4.2"),
        ("do you match lower prices from other websites", "7.4"),
    ]
    for query_str, expected_top1 in cases:
        pol_res = svc.retrieve_policies(PolicyRetrievalQuery(query=query_str, limit=3))
        assert pol_res.candidates, f"No policy candidates for {query_str!r}"
        assert pol_res.candidates[0].section_id == expected_top1, (
            f"For {query_str!r}, expected {expected_top1}, got {[c.section_id for c in pol_res.candidates]}"
        )

    # Verify cross-reference hydration on 6.2 -> references 1.7
    r_62 = svc.retrieve_policies(PolicyRetrievalQuery(query="section 6.2", limit=1))
    assert r_62.candidates[0].section_id == "6.2"
    ref_ids = [s.section_id for s in r_62.candidates[0].resolved_cross_references]
    assert "1.7" in ref_ids

    # Verify policy-gap signal detection on uncovered topics
    r_gap = svc.retrieve_policies(PolicyRetrievalQuery(query="no cost EMI on credit card", limit=3))
    assert "emi_or_installment_financing" in r_gap.policy_gap_signals


def test_fastapi_phase2_retrieval_endpoints(isolated_official_db: Path, tmp_path: Path) -> None:
    full_code_dir = Path(__file__).resolve().parents[2]
    settings = Settings(
        data_dir=full_code_dir / "data",
        db_path=isolated_official_db,
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
        reports_dir=tmp_path / "reports",
    )
    client = TestClient(create_app(settings))

    # 1. GET /api/v1/retrieval/status
    r_status = client.get("/api/v1/retrieval/status")
    assert r_status.status_code == 200
    s_body = r_status.json()
    assert s_body["ready"] is True
    assert s_body["product_count"] == 5000
    assert s_body["fts5_available"] is True
    assert s_body["semantic_available"] is True

    # 2. POST /api/v1/retrieval/products
    r_prod = client.post(
        "/api/v1/retrieval/products",
        json={"query": "65W USB-C charger", "limit": 5},
    )
    assert r_prod.status_code == 200
    p_body = r_prod.json()
    assert p_body["eligible_candidate_count"] > 0
    assert all(c["constraint_validation"]["passed"] is True for c in p_body["ranked_candidates"])

    # Invalid constraint bounds -> 400 INVALID_FILTER structured response
    r_bad = client.post(
        "/api/v1/retrieval/products",
        json={
            "query": "shoes",
            "limit": 5,
            "constraints": {"min_price_inr": 2000, "max_price_inr": 1000},
        },
    )
    assert r_bad.status_code == 400
    assert r_bad.json()["error"]["code"] == "INVALID_FILTER"

    # Bounded limit validation -> 422 REQUEST_VALIDATION_ERROR
    r_over_limit = client.post(
        "/api/v1/retrieval/products",
        json={"query": "shoes", "limit": 999},
    )
    assert r_over_limit.status_code == 422

    # 3. POST /api/v1/retrieval/policies
    r_pol = client.post(
        "/api/v1/retrieval/policies",
        json={"query": "free delivery order amount", "limit": 3},
    )
    assert r_pol.status_code == 200
    assert r_pol.json()["candidates"][0]["section_id"] == "2.1"
