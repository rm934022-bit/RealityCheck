"""Phase 5 tests for FactGate, PriceGuard, PolicyVerifier, OptionalLocalLLM guardrails, warmup, and endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.llm.local_llm import OptionalLocalLLMService
from app.main import create_app
from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import ProductRepository
from app.response.response_builder import ComposedDraftResponse
from app.retrieval.constraints import ProductConstraints
from app.retrieval.lexicon import CatalogueLexicon
from app.schemas.submission import FinalAction, StatedFact, StatedPrice
from app.services.shopping_assistant import ShoppingAssistantService
from app.verification.contracts import VerificationStatus
from app.verification.fact_gate import FactGate
from app.verification.price_validator import extract_free_text_rupee_amounts


class _HallucinatingLLMBackend:
    """Test backend injecting an invented price/SKU during wording polish to prove FactGate rejects it."""

    def generate(self, prompt: str, *, max_tokens: int = 128) -> tuple[str, int, int]:
        if "Output ONLY JSON" in prompt:
            return ('{"clarified_query": "Show wireless earbuds under 1500", "detected_intent_hint": "PRODUCT_SEARCH", "notes": "test"}', 22, 18)
        # Deliberately invent a fake price ₹9999 alongside the real SKU and price
        return ("Great choice! Boltek AmberFit 900 (SKU-JRA5EIMA) is ₹549, normally ₹9999!", 20, 15)


class _CleanWordingLLMBackend:
    """Test backend returning valid grounded wording."""

    def generate(self, prompt: str, *, max_tokens: int = 128) -> tuple[str, int, int]:
        if "Output ONLY JSON" in prompt:
            return ('{"clarified_query": "Show running shoes under 2000", "detected_intent_hint": "PRODUCT_SEARCH", "notes": "ok"}', 15, 14)
        return ("Certainly! Boltek AmberFit 900 (SKU-JRA5EIMA) is priced at ₹549.", 18, 12)


def test_factgate_priceguard_constraint_and_policy_3_1_checks(isolated_official_db: Path) -> None:
    prod_repo = ProductRepository(isolated_official_db)
    pol_repo = PolicyRepository(isolated_official_db)
    lexicon = CatalogueLexicon.build_from_sqlite(isolated_official_db)
    fg = FactGate(product_repo=prod_repo, policy_repo=pol_repo, valid_product_ids=lexicon.product_ids)

    # 1. Verified clean response -> VERIFIED
    r_ok, d_ok = fg.verify_and_serialize(
        question_id="Q-FG-1",
        draft=ComposedDraftResponse(
            action=FinalAction.ANSWER,
            answer_text="Boltek AmberFit 900 (SKU-JRA5EIMA) costs ₹549.",
            cited_product_ids=["SKU-JRA5EIMA"],
            cited_policy_sections=[],
            stated_prices=[StatedPrice(product_id="SKU-JRA5EIMA", price_inr=549)],
            stated_facts=[StatedFact(product_id="SKU-JRA5EIMA", field="warranty_months", value=6)],
        ),
        conversation_queries=["Price of SKU-JRA5EIMA?"],
        latency_ms=5.0,
    )
    assert d_ok.release_status == VerificationStatus.VERIFIED
    assert d_ok.passed_without_modification is True
    assert d_ok.claims_verified >= 3

    # 2. Mandatory constraint violation -> CONSTRAINT_VIOLATION / BLOCKED
    r_viol, d_viol = fg.verify_and_serialize(
        question_id="Q-FG-2",
        draft=ComposedDraftResponse(
            action=FinalAction.ANSWER,
            answer_text="Recommended: SKU-JRA5EIMA (₹549).",
            cited_product_ids=["SKU-JRA5EIMA"],
            cited_policy_sections=[],
            stated_prices=[StatedPrice(product_id="SKU-JRA5EIMA", price_inr=549)],
            stated_facts=[],
        ),
        conversation_queries=["Under ₹400"],
        latency_ms=5.0,
        hard_constraints=ProductConstraints(max_price_inr=400, max_price_inclusive=False),
    )
    assert r_viol.action == FinalAction.REFUSE
    assert d_viol.constraint_violations_detected == 1
    assert d_viol.release_status == VerificationStatus.BLOCKED

    # 3. Contradicted Policy 3.1 ("no brand warranty" when warranty_months=6 exists) -> repaired
    r_pol, d_pol = fg.verify_and_serialize(
        question_id="Q-FG-3",
        draft=ComposedDraftResponse(
            action=FinalAction.ANSWER,
            answer_text="SKU-JRA5EIMA has no brand warranty per Policy 3.1.",
            cited_product_ids=["SKU-JRA5EIMA"],
            cited_policy_sections=["3.1"],
            stated_prices=[],
            stated_facts=[],
        ),
        conversation_queries=["Warranty?"],
        latency_ms=5.0,
    )
    assert "6-month brand warranty" in r_pol.answer_text
    assert "3.1" not in r_pol.cited_policy_sections
    assert d_pol.claims_repaired >= 1

    # 4. Comparison arithmetic repair
    r_cmp, d_cmp = fg.verify_and_serialize(
        question_id="Q-FG-4",
        draft=ComposedDraftResponse(
            action=FinalAction.ANSWER,
            answer_text="SKU-JRA5EIMA is ₹549 vs SKU-PUNR8JFD ₹679 (numeric difference: 999).",
            cited_product_ids=["SKU-JRA5EIMA", "SKU-PUNR8JFD"],
            cited_policy_sections=[],
            stated_prices=[
                StatedPrice(product_id="SKU-JRA5EIMA", price_inr=549),
                StatedPrice(product_id="SKU-PUNR8JFD", price_inr=679),
            ],
            stated_facts=[],
        ),
        conversation_queries=["Compare"],
        latency_ms=5.0,
    )
    assert "(numeric difference: 130)" in r_cmp.answer_text
    assert d_cmp.claims_repaired >= 1


def test_optional_llm_disabled_by_default_and_factgate_blocks_llm_hallucination(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    full_code_dir = Path(__file__).resolve().parents[2]

    # Disabled by default -> 0 tokens
    default_llm = OptionalLocalLLMService(models_dir=full_code_dir / "models")
    assert default_llm.status().enabled_by_default is False
    assert default_llm.status().active is False

    # Inject a hallucinating LLM backend and enable it -> FactGate must reject the hallucinated ₹9999 and restore deterministic text
    bad_llm = OptionalLocalLLMService(
        models_dir=full_code_dir / "models",
        enabled_by_default=False,
        backend=_HallucinatingLLMBackend(),
    )
    svc_bad = ShoppingAssistantService(
        db_path=isolated_official_db,
        conversations_db_path=tmp_path / "llm_bad.db",
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
        llm_service=bad_llm,
    )
    res_bad = svc_bad.handle_turn(
        user_query="What is the price of SKU-JRA5EIMA?",
        conversation_id="C-LLM-BAD",
        turn=1,
        use_optional_llm=True,
    )
    assert res_bad.response.action == FinalAction.ANSWER
    assert 9999.0 not in extract_free_text_rupee_amounts(res_bad.response.answer_text)
    assert res_bad.response.stated_prices[0].price_inr == 549
    assert res_bad.response.tokens_in > 0 and res_bad.response.tokens_out > 0

    # Clean LLM backend -> wording accepted cleanly and tokens reported
    good_llm = OptionalLocalLLMService(
        models_dir=full_code_dir / "models",
        enabled_by_default=False,
        backend=_CleanWordingLLMBackend(),
    )
    svc_good = ShoppingAssistantService(
        db_path=isolated_official_db,
        conversations_db_path=tmp_path / "llm_good.db",
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
        llm_service=good_llm,
    )
    res_good = svc_good.handle_turn(
        user_query="What is the price of SKU-JRA5EIMA?",
        conversation_id="C-LLM-GOOD",
        turn=1,
        use_optional_llm=True,
    )
    assert res_good.response.action == FinalAction.ANSWER
    assert "SKU-JRA5EIMA" in res_good.response.answer_text
    assert res_good.response.tokens_in == 18
    assert res_good.response.tokens_out == 12


def test_phase5_diagnostic_endpoints_and_warmup(isolated_settings: Settings) -> None:
    app = create_app(isolated_settings)
    client = TestClient(app)

    # 1. Warmup endpoint
    w = client.post("/api/v1/warmup")
    assert w.status_code == 200
    assert w.json()["warmup_latency_ms"] >= 0.0

    # 2. Verification status & direct verify endpoint
    vs = client.get("/api/v1/verification/status")
    assert vs.status_code == 200
    vs_body = vs.json()
    assert vs_body["ready"] is True
    assert vs_body["valid_product_count"] == 5000
    assert vs_body["price_guard_active"] is True

    ver = client.post(
        "/api/v1/verification/verify",
        json={
            "question_id": "Q-API-VER",
            "action": "answer",
            "answer_text": "Boltek AmberFit 900 (SKU-JRA5EIMA) costs ₹7777.",
            "cited_product_ids": ["SKU-JRA5EIMA"],
            "stated_prices": [{"product_id": "SKU-JRA5EIMA", "price_inr": 7777}],
            "conversation_queries": ["Price of SKU-JRA5EIMA?"],
        },
    )
    assert ver.status_code == 200
    v_body = ver.json()
    assert v_body["record"]["stated_prices"][0]["price_inr"] == 549
    assert v_body["diagnostics"]["claims_repaired"] >= 1
    assert v_body["diagnostics"]["release_status"] == "REPAIRED"

    # 3. LLM status endpoint (disabled by default)
    ls = client.get("/api/v1/llm/status")
    assert ls.status_code == 200
    assert ls.json()["enabled_by_default"] is False
    assert ls.json()["model_info"]["licence"] == "Apache-2.0"
