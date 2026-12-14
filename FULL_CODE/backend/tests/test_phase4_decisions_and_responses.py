"""Phase 4 tests for variant fact agreement, decision rules, policy 3.1 warranty, and comparison arithmetic."""

from __future__ import annotations

from pathlib import Path

from app.decision.reason_codes import DecisionReasonCode
from app.schemas.submission import FinalAction
from app.services.shopping_assistant import ShoppingAssistantService
from app.verification.price_validator import extract_free_text_rupee_amounts


def _make_assistant(isolated_official_db: Path, conv_db: Path) -> ShoppingAssistantService:
    full_code_dir = Path(__file__).resolve().parents[2]
    return ShoppingAssistantService(
        db_path=isolated_official_db,
        conversations_db_path=conv_db,
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
    )


def test_variant_fact_agreement_versus_disagreement_decisions(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    svc = _make_assistant(isolated_official_db, tmp_path / "var_convs.db")

    # 1. Multiple variants with IDENTICAL price_inr (Boltek CoralGrip power bank: both ₹849) -> ANSWER
    r_same_price = svc.handle_turn(
        user_query="What is the price of Boltek CoralGrip power bank?",
        conversation_id="C-VAR-1",
        turn=1,
    )
    assert r_same_price.response.action == FinalAction.ANSWER
    assert r_same_price.diagnostics.reason_code == DecisionReasonCode.VARIANTS_AGREE
    assert set(r_same_price.response.cited_product_ids) >= {"SKU-QOY258FF", "SKU-STBR7JZN"}

    # 2. Same product line where variants AGREE on stock_status (Boltek CoralMini keyboard: both in_stock) -> ANSWER,
    #    but DISAGREE on price_inr (₹319 vs ₹649) -> CLARIFY!
    r_same_stock = svc.handle_turn(
        user_query="Is Boltek CoralMini keyboard in stock?",
        conversation_id="C-VAR-2",
        turn=1,
    )
    assert r_same_stock.response.action == FinalAction.ANSWER
    assert r_same_stock.diagnostics.reason_code == DecisionReasonCode.VARIANTS_AGREE

    r_diff_price = svc.handle_turn(
        user_query="What is the price of Boltek CoralMini keyboard?",
        conversation_id="C-VAR-3",
        turn=1,
    )
    assert r_diff_price.response.action == FinalAction.CLARIFY
    assert r_diff_price.diagnostics.reason_code == DecisionReasonCode.VARIANTS_DISAGREE
    assert len(r_diff_price.response.cited_product_ids) >= 2


def test_missing_attribute_refusal_versus_policy_3_1_warranty_and_comparison_arithmetic(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    svc = _make_assistant(isolated_official_db, tmp_path / "attr_convs.db")

    # 1. Absent non-warranty attribute (water_resistant missing on SKU-ON45FADI) -> REFUSE
    r_missing = svc.handle_turn(
        user_query="Is Ghoomo CometMax blue backpack water resistant?",
        conversation_id="C-MISS-1",
        turn=1,
    )
    assert r_missing.response.action == FinalAction.REFUSE
    assert r_missing.diagnostics.reason_code == DecisionReasonCode.ATTRIBUTE_MISSING
    assert r_missing.response.cited_product_ids == []
    assert r_missing.response.stated_facts == []

    # 2. Absent warranty_months (Kesariya AeroMax jeans SKU-SR6IDF3F) -> ANSWER citing Policy 3.1 (and never fabricating warranty_months=0!)
    r_warr_absent = svc.handle_turn(
        user_query="Does Kesariya AeroMax black jeans carry a brand warranty?",
        conversation_id="C-WARR-1",
        turn=1,
    )
    assert r_warr_absent.response.action == FinalAction.ANSWER
    assert r_warr_absent.diagnostics.reason_code == DecisionReasonCode.WARRANTY_ABSENT_POLICY_3_1
    assert "SKU-SR6IDF3F" in r_warr_absent.response.cited_product_ids
    assert "3.1" in r_warr_absent.response.cited_policy_sections
    assert not any(sf.field == "warranty_months" for sf in r_warr_absent.response.stated_facts)

    # 3. Present warranty_months (Grindora BreezeTrek kettle SKU-SAOR1WF3 = 24 months) -> ANSWER with stated_fact=24
    r_warr_pres = svc.handle_turn(
        user_query="What is the warranty on Grindora BreezeTrek electric kettle?",
        conversation_id="C-WARR-2",
        turn=1,
    )
    assert r_warr_pres.response.action == FinalAction.ANSWER
    assert any(
        sf.product_id == "SKU-SAOR1WF3" and sf.field == "warranty_months" and sf.value == 24
        for sf in r_warr_pres.response.stated_facts
    )

    # 4. Comparison arithmetic: SKU-JRA5EIMA (₹549) vs SKU-PUNR8JFD (₹679)
    #    Every rupee token in answer_text must be an exact price/MRP/discount of a cited SKU (never ₹130 delta!)
    r_cmp = svc.handle_turn(
        user_query="Which is cheaper, SKU-JRA5EIMA or SKU-PUNR8JFD?",
        conversation_id="C-CMP-1",
        turn=1,
    )
    assert r_cmp.response.action == FinalAction.ANSWER
    assert set(r_cmp.response.cited_product_ids) == {"SKU-JRA5EIMA", "SKU-PUNR8JFD"}
    rupee_tokens = extract_free_text_rupee_amounts(r_cmp.response.answer_text)
    assert 549.0 in rupee_tokens and 679.0 in rupee_tokens
    assert 130.0 not in rupee_tokens
    assert "130" in r_cmp.response.answer_text
