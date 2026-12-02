from pathlib import Path
from fastapi.testclient import TestClient

from backend.app.api.routes import set_pipeline
from backend.app.db.schemas import ChatRequest, GroundedModelOutput, ProductClaim
from backend.app.ingestion.ingest import ingest_dataset
from backend.app.llm.adapters import CorruptModelTestAdapter
from backend.app.main import create_app
from backend.app.pipeline import ShoppingAssistantPipeline
from backend.app.retrieval.build_index import build_faiss_indexes
from backend.app.retrieval.embeddings import HashingFallbackEmbedder
from backend.app.retrieval.hybrid import HybridRetriever


def _build_test_pipeline(tmp_path: Path) -> ShoppingAssistantPipeline:
    db_file = tmp_path / "rc_phase3.db"
    ingest_dataset(
        source_dir=Path("data/dev"),
        db_path=db_file,
        mapping_path=Path("data/schema_mapping.json"),
    )
    embedder = HashingFallbackEmbedder(dimension=384)
    prod_idx = tmp_path / "prod.faiss"
    prod_map = tmp_path / "prod.json"
    pol_idx = tmp_path / "pol.faiss"
    pol_map = tmp_path / "pol.json"
    build_faiss_indexes(
        db_path=db_file,
        product_index_path=prod_idx,
        product_id_map_path=prod_map,
        policy_index_path=pol_idx,
        policy_id_map_path=pol_map,
        embedder=embedder,
    )
    retriever = HybridRetriever(
        db_path=db_file,
        product_index_path=prod_idx,
        product_id_map_path=prod_map,
        policy_index_path=pol_idx,
        policy_id_map_path=pol_map,
        embedder=embedder,
    )
    return ShoppingAssistantPipeline(retriever=retriever, db_path=db_file)


def test_verifier_blocks_corrupt_ai_prices_and_fake_skus(tmp_path: Path) -> None:
    pipeline = _build_test_pipeline(tmp_path)

    # Corrupt adapter intentionally outputs ₹1 instead of ₹1,299, fake SKU RC-FAKE-999, fake policy POL-FAKE-404
    corrupt_adapter = CorruptModelTestAdapter()
    resp = pipeline.handle_chat(
        ChatRequest(message="Tell me about RC-APP-101"),
        model_adapter=corrupt_adapter,
    )

    assert resp.verification.passed is False
    assert any("RC-FAKE-999" in msg for msg in resp.verification.rejected_claims)
    assert any("POL-FAKE-404" in msg for msg in resp.verification.rejected_claims)
    assert any("price_inr" in msg for msg in resp.verification.rejected_claims)

    # Rendered answer & product payload MUST contain real DB price ₹1,299, never ₹1
    assert "1,299" in resp.answer_text
    assert "only ₹1" not in resp.answer_text
    assert len(resp.products) == 1
    assert resp.products[0].product_id == "RC-APP-101"
    assert resp.products[0].verified_price_inr == 1299.0


def test_verifier_blocks_false_instock_claim_and_out_of_catalogue_hallucination(tmp_path: Path) -> None:
    pipeline = _build_test_pipeline(tmp_path)

    # RC-APP-103 has stock_qty=0 (in_stock=False). Force corrupt LLM to claim in_stock=True.
    bad_stock_adapter = CorruptModelTestAdapter(
        forced_output=GroundedModelOutput(
            response_type="verified_answer",
            product_ids=["RC-APP-103"],
            claims=[ProductClaim(product_id="RC-APP-103", field="in_stock", claimed_value=True)],
            answer_text="RC-APP-103 is in stock and ready to ship for ₹1,599.",
        )
    )
    resp = pipeline.handle_chat(
        ChatRequest(message="Is RC-APP-103 available?"),
        model_adapter=bad_stock_adapter,
    )
    assert resp.verification.passed is False
    assert "Out of stock" in resp.answer_text
    assert resp.products[0].in_stock is False

    # Out-of-catalogue iPhone hallucination gets converted into refusal
    iphone_hallucination = CorruptModelTestAdapter()
    resp2 = pipeline.handle_chat(
        ChatRequest(message="Do you sell iPhones?"),
        model_adapter=iphone_hallucination,
    )
    assert resp2.response_type == "refusal"
    assert resp2.products == []
    assert "iPhone 16" not in resp2.answer_text


def test_ambiguous_blue_running_shoe_triggers_clarification(tmp_path: Path) -> None:
    pipeline = _build_test_pipeline(tmp_path)
    resp = pipeline.handle_chat(ChatRequest(message="What's the price of the blue running shoe?"))
    assert resp.response_type == "clarification"
    assert len(resp.products) >= 3
    assert len(resp.clarification_options) >= 3


def test_unsupported_spec_and_60_day_return_policy(tmp_path: Path) -> None:
    pipeline = _build_test_pipeline(tmp_path)

    mug_resp = pipeline.handle_chat(ChatRequest(message="Is RC-HOM-404 waterproof?"))
    assert mug_resp.response_type == "refusal"

    ret_resp = pipeline.handle_chat(ChatRequest(message="Can I return this after 60 days?"))
    assert ret_resp.response_type == "verified_answer"
    assert any(pol.section_id == "POL-RET-01" for pol in ret_resp.policies)
    assert "14" in ret_resp.answer_text


def test_fastapi_endpoints_end_to_end(tmp_path: Path) -> None:
    pipeline = _build_test_pipeline(tmp_path)
    set_pipeline(pipeline)
    try:
        app = create_app()
        client = TestClient(app)

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["product_count"] >= 50

        prods = client.get("/api/products", params={"category": "Apparel", "max_price": 2000, "color": "Black"})
        assert prods.status_code == 200
        data = prods.json()
        assert data["total"] >= 2
        assert all(it["price_inr"] <= 2000 and it["color"] == "Black" for it in data["items"])

        # Multi-turn conversation over HTTP
        t1 = client.post("/api/chat", json={"message": "Show me cotton shirts."}).json()
        cid = t1["conversation_id"]
        t2 = client.post("/api/chat", json={"conversation_id": cid, "message": "Under ₹2,000."}).json()
        t3 = client.post("/api/chat", json={"conversation_id": cid, "message": "Only black ones."}).json()
        assert t3["active_constraints"]["material"] == "Cotton"
        assert t3["active_constraints"]["max_price_inr"] == 2000.0
        assert t3["active_constraints"]["color"] == "Black"
        assert len(t3["products"]) >= 2
        assert t3["telemetry"]["latency_ms"] >= 0
        assert t3["telemetry"]["input_tokens"] > 0

        # Evaluation endpoint runs cleanly
        ev = client.post("/api/evaluation/run").json()
        assert ev["has_run"] is True
        assert ev["metrics"]["answer_helpfulness"] is None
        assert ev["metrics"]["groundedness"] == 1.0
    finally:
        set_pipeline(None)
