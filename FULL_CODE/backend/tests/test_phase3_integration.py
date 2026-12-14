"""Phase 3 end-to-end integration tests: retrieval execution, variant agreement, FastAPI endpoints, and OpenMP safety."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.intelligence.ambiguity_detector import AmbiguityDetector
from app.intelligence.contracts import IntelligenceParseRequest, RequestedFact
from app.intelligence.intelligence_service import IntelligenceService
from app.main import create_app


def test_intelligence_analyze_exclusions_warranty_policy_and_variant_fact_agreement(
    phase3_intelligence_service: IntelligenceService,
) -> None:
    # 1. Exclusions ("Show t-shirts under ₹800 not black") must guarantee zero black products in ranked_candidates
    res_excl = phase3_intelligence_service.analyze(
        IntelligenceParseRequest(query="Show t-shirts under ₹800 not black", limit=10)
    )
    assert res_excl.product_retrieval is not None
    assert len(res_excl.product_retrieval.ranked_candidates) >= 1
    for cand in res_excl.product_retrieval.ranked_candidates:
        assert cand.product.price_inr < 800
        assert str(cand.product.attributes.get("colour", "")).lower() != "black"

    # 2. Product warranty question automatically retrieves BOTH product evidence AND Policy Section 3.1
    res_warr = phase3_intelligence_service.analyze(
        IntelligenceParseRequest(query="Does Threadcraft Ruhaani kurti have a brand warranty?", limit=5)
    )
    assert res_warr.product_retrieval is not None and len(res_warr.product_retrieval.ranked_candidates) >= 1
    assert res_warr.policy_retrieval is not None
    pol_ids = [c.section.section_id for c in res_warr.policy_retrieval.candidates]
    assert "3.1" in pol_ids

    # 3. Identity ambiguity vs Factual disagreement across multiple variants:
    # Take two real products from 'Show cotton shirts under ₹1500' and test agreement on sub_category vs disagreement on price_inr
    res_shirts = phase3_intelligence_service.analyze(
        IntelligenceParseRequest(query="Show cotton shirts under ₹1500", limit=10)
    )
    assert res_shirts.product_retrieval is not None
    products = [c.product for c in res_shirts.product_retrieval.ranked_candidates]
    assert len(products) >= 2

    agree_cat, ambig_cat = AmbiguityDetector.evaluate_variant_fact_agreement(
        products, [RequestedFact(field="sub_category")]
    )
    assert agree_cat[0].all_variants_agree is True
    assert any(a.code == "IDENTITY_VARIANT_MULTIPLICITY_FACT_AGREEMENT" for a in ambig_cat)
    assert not any(a.code == "FACTUAL_VARIANT_DISAGREEMENT" for a in ambig_cat)

    distinct_prices = {p.price_inr for p in products}
    if len(distinct_prices) >= 2:
        agree_price, ambig_price = AmbiguityDetector.evaluate_variant_fact_agreement(
            products, [RequestedFact(field="price_inr")]
        )
        assert agree_price[0].all_variants_agree is False
        assert any(a.code == "FACTUAL_VARIANT_DISAGREEMENT" for a in ambig_price)


def test_fastapi_intelligence_endpoints_and_openmp_concurrent_isolation(isolated_settings: Settings) -> None:
    app = create_app(isolated_settings)
    client = TestClient(app)

    # 1. GET /api/v1/intelligence/status
    st = client.get("/api/v1/intelligence/status")
    assert st.status_code == 200
    st_body = st.json()
    assert st_body["ready"] is True
    assert st_body["attribute_registry_count"] == 158
    assert len(st_body["supported_intents"]) == 16

    # 2. POST /api/v1/intelligence/parse
    pr = client.post(
        "/api/v1/intelligence/parse",
        json={"query": "Kridaa TerraFusion yoga mat kitne ka hai aur stock mein hai kya?"},
    )
    assert pr.status_code == 200
    pr_body = pr.json()
    assert pr_body["primary_intent"] == "PRICE_LOOKUP"
    assert "STOCK_LOOKUP" in pr_body["secondary_intents"]
    assert pr_body["parsing_latency_ms"] >= 0.0

    # 3. POST /api/v1/intelligence/analyze
    an = client.post(
        "/api/v1/intelligence/analyze",
        json={"query": "sabse sasta 65W charger dikhao", "limit": 5},
    )
    assert an.status_code == 200
    an_body = an.json()
    assert an_body["plan"]["primary_intent"] == "PRODUCT_SUPERLATIVE"
    assert an_body["product_retrieval"]["eligible_candidate_count"] >= 1
    assert an_body["parsing_latency_ms"] >= 0.0
    assert an_body["retrieval_latency_ms"] >= 0.0

    # 4. Concurrent multi-thread stress test (8 workers x 64 hybrid analyze calls) + macOS OpenMP process-isolation check
    stress_queries = [
        "Show cotton shirts under ₹1,000 not black",
        "Which is cheaper, the purple one or teal one in water bottles?",
        "Glowveda GlideGo lip balm return hoga kya agar seal khol diya?",
        "sabse sasta 65W charger dikhao",
    ]

    def _hit(idx: int) -> str:
        resp = client.post(
            "/api/v1/intelligence/analyze",
            json={"query": stress_queries[idx % len(stress_queries)], "limit": 5},
        )
        assert resp.status_code == 200
        return resp.json()["plan"]["primary_intent"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        intents = list(pool.map(_hit, range(64)))

    assert len(intents) == 64
    if sys.platform == "darwin":
        assert "faiss" not in sys.modules, "faiss must remain isolated in faiss_worker subprocess on macOS!"
