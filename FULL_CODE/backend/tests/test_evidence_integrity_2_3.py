"""Phase 1 RealityCheck 2.3 — Backend evidence integrity, immutable binding & multi-turn isolation tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.response.response_builder import ComposedDraftResponse
from app.schemas.submission import FinalAction, StatedPrice
from app.schemas.verification import VerificationStatus
from app.services.shopping_assistant import ShoppingAssistantService


@pytest.fixture(scope="module")
def assistant(tmp_path_factory: pytest.TempPathFactory) -> ShoppingAssistantService:
    cfg = get_settings()
    conv_db = tmp_path_factory.mktemp("ev23") / "conversations.db"
    return ShoppingAssistantService(
        db_path=cfg.db_path,
        conversations_db_path=conv_db,
        indexes_dir=cfg.indexes_dir,
        models_dir=cfg.models_dir,
        embedding_model_name=cfg.embedding_model_name,
    )


def test_screenshot_earbuds_then_hi_does_not_leak_or_verify_unrelated_skus(
    assistant: ShoppingAssistantService,
) -> None:
    """Reproduces the exact live C-1174FD3F26 scenario: earbuds search -> 'hi' -> 'more'."""
    t1 = assistant.handle_turn(
        user_query="Show in stock Wireless Earbuds under ₹2,000",
        conversation_id="EV23-REPRO-1",
        turn=1,
    )
    assert t1.response.action == FinalAction.ANSWER
    expected_t1 = ["SKU-YCZ54RNA", "SKU-63COSU5W", "SKU-BVN1QOJ2", "SKU-585URL55", "SKU-YUWZQWCU"]
    assert t1.response.cited_product_ids == expected_t1
    assert t1.recommended_product_ids == expected_t1
    assert t1.supporting_product_ids == []
    assert t1.message_id.startswith("M-")
    assert t1.response_id.startswith("R-")
    assert t1.diagnostics.verification.response_id == t1.response_id
    assert t1.diagnostics.verification.release_status == VerificationStatus.VERIFIED

    # Turn 2: pure social greeting 'hi' emits conversational ANSWER with zero products & never receives green Verified badge
    t2 = assistant.handle_turn(
        user_query="hi",
        conversation_id="EV23-REPRO-1",
        turn=2,
    )
    assert t2.response.action == FinalAction.ANSWER
    assert t2.response.cited_product_ids == []
    assert t2.recommended_product_ids == []
    assert t2.supporting_product_ids == []
    assert t2.message_id != t1.message_id
    assert t2.response_id != t1.response_id
    assert t2.diagnostics.verification.response_id == t2.response_id
    assert t2.diagnostics.verification.release_status == VerificationStatus.NOT_APPLICABLE
    assert t2.diagnostics.verification.verification_scope == "conversational"
    assert t2.diagnostics.verification.facts_verified is False
    assert t2.diagnostics.retrieval_latency_ms == 0.0

    # Turn 3: explicit pagination 'more' cleanly resumes Turn 1 context without duplicates
    t3 = assistant.handle_turn(
        user_query="more",
        conversation_id="EV23-REPRO-1",
        turn=3,
    )
    assert t3.response.action == FinalAction.ANSWER
    assert len(t3.recommended_product_ids) > 0
    assert set(t3.recommended_product_ids).isdisjoint(set(expected_t1))

    # Reload persisted history and confirm immutable IDs & evidence match turn-by-turn
    hist = assistant.list_conversation_messages("EV23-REPRO-1")
    assert hist.total_turns == 3
    m1, m2, m3 = hist.messages
    assert m1.message_id == t1.message_id and m1.response_id == t1.response_id
    assert m1.recommended_product_ids == expected_t1
    assert m2.message_id == t2.message_id and m2.response_id == t2.response_id
    assert m2.cited_product_ids == []
    assert m2.verification is not None and m2.verification.release_status != VerificationStatus.VERIFIED
    assert m3.recommended_product_ids == t3.recommended_product_ids


def test_recommendations_vs_supporting_and_policy_and_interleaved_conversations(
    assistant: ShoppingAssistantService,
) -> None:
    """Checks lookup/comparison/policy evidence separation & zero cross-conversation contamination."""
    # Conversation A: earbuds browse -> policy follow-up
    a1 = assistant.handle_turn(
        user_query="Show in stock Wireless Earbuds under ₹2,000",
        conversation_id="EV23-CONV-A",
        turn=1,
    )
    # Conversation B interleaved: backpacks browse
    b1 = assistant.handle_turn(
        user_query="Backpacks under 2000",
        conversation_id="EV23-CONV-B",
        turn=1,
    )
    # Conversation A Turn 2: shipping policy question
    a2 = assistant.handle_turn(
        user_query="Is shipping free for an order worth ₹499?",
        conversation_id="EV23-CONV-A",
        turn=2,
    )
    # Conversation B Turn 2: single comparison
    b2 = assistant.handle_turn(
        user_query="Which is cheaper, SKU-JRA5EIMA or SKU-PUNR8JFD?",
        conversation_id="EV23-CONV-B",
        turn=2,
    )

    assert a1.recommended_product_ids and not a1.supporting_product_ids
    assert b1.recommended_product_ids and set(a1.recommended_product_ids).isdisjoint(set(b1.recommended_product_ids))
    assert a2.response.cited_product_ids == []
    assert "2.1" in a2.response.cited_policy_sections
    assert a2.recommended_product_ids == []
    assert a2.supporting_product_ids == []
    assert b2.response.action == FinalAction.ANSWER
    assert b2.recommended_product_ids == []
    assert set(b2.supporting_product_ids) == {"SKU-JRA5EIMA", "SKU-PUNR8JFD"}


def test_factgate_blocks_answer_when_rendered_sku_disagrees_with_cited_evidence(
    assistant: ShoppingAssistantService,
) -> None:
    """FactGate must block release if rendered prose references SKUs absent from cited_product_ids."""
    fg = assistant.fact_gate
    draft = ComposedDraftResponse(
        action=FinalAction.ANSWER,
        answer_text="Recommended option: SKU-VSON1TNH costs ₹949.",
        cited_product_ids=["SKU-YCZ54RNA"],
        cited_policy_sections=[],
        stated_prices=[StatedPrice(product_id="SKU-YCZ54RNA", price_inr=1849)],
        stated_facts=[],
    )
    record, diag = fg.verify_and_serialize(
        question_id="TEST-SKU-DISAGREE",
        draft=draft,
        conversation_queries=["Show earbuds"],
        latency_ms=1.0,
    )
    assert record.action == FinalAction.REFUSE
    assert diag.release_status == VerificationStatus.BLOCKED
    assert diag.relevance_verified is False
