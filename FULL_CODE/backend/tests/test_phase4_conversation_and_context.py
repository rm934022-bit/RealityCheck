"""Phase 4 tests for SQLite conversation persistence, isolation, turn ordering, context, and clarification."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.conversation.contracts import ConstraintOp, TopicTransitionType
from app.conversation.state_repository import ConversationPermissionError, DuplicateTurnError
from app.schemas.submission import FinalAction
from app.services.shopping_assistant import ShoppingAssistantService


def _make_assistant(isolated_official_db: Path, conv_db: Path) -> ShoppingAssistantService:
    full_code_dir = Path(__file__).resolve().parents[2]
    return ShoppingAssistantService(
        db_path=isolated_official_db,
        conversations_db_path=conv_db,
        indexes_dir=full_code_dir / "storage" / "indexes",
        models_dir=full_code_dir / "models",
    )


def test_conversation_persistence_restart_isolation_and_turn_ordering(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    conv_db = tmp_path / "persistent_convs.db"
    svc1 = _make_assistant(isolated_official_db, conv_db)

    # User A starts a wireless earbuds search under ₹2000 with session ownership token
    r_a1 = svc1.handle_turn(
        user_query="Show wireless earbuds under ₹2000",
        conversation_id="C-USER-A",
        turn=1,
        session_token="secret-token-a",
    )
    assert r_a1.response.action == FinalAction.ANSWER

    # User B starts an independent shirts search under ₹800 with a different token
    r_b1 = svc1.handle_turn(
        user_query="Show cotton shirts under ₹800",
        conversation_id="C-USER-B",
        turn=1,
        session_token="secret-token-b",
    )
    assert r_b1.response.action == FinalAction.ANSWER

    # Duplicate turn 1 or skipped turn 3 on C-USER-A must raise DuplicateTurnError
    with pytest.raises(DuplicateTurnError):
        svc1.handle_turn(
            user_query="Only black",
            conversation_id="C-USER-A",
            turn=1,
            session_token="secret-token-a",
        )
    with pytest.raises(DuplicateTurnError):
        svc1.handle_turn(
            user_query="Only black",
            conversation_id="C-USER-A",
            turn=3,
            session_token="secret-token-a",
        )

    # Cross-session access with wrong or missing token must raise ConversationPermissionError (HTTP 403)
    with pytest.raises(ConversationPermissionError):
        svc1.get_conversation("C-USER-A", session_token="secret-token-b")

    # Simulate backend restart with a brand-new ShoppingAssistantService instance on the same conv_db
    svc2 = _make_assistant(isolated_official_db, conv_db)
    r_a2 = svc2.handle_turn(
        user_query="Only black",
        conversation_id="C-USER-A",
        turn=2,
        session_token="secret-token-a",
    )
    assert r_a2.response.action == FinalAction.ANSWER
    assert r_a2.state.active_sub_category == "Wireless Earbuds"
    assert r_a2.state.active_budget.max_price_inr == 2000
    assert r_a2.state.active_budget.max_price_inclusive is False

    # Verify User B's state was completely unaffected by User A's turns
    state_b = svc2.get_conversation("C-USER-B", session_token="secret-token-b")
    assert state_b.active_sub_category == "Shirts"
    assert state_b.active_budget.max_price_inr == 800


def test_constraint_inheritance_policy_detour_topic_switch_and_pending_clarification(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    svc = _make_assistant(isolated_official_db, tmp_path / "flow_convs.db")

    # 1. Multi-turn chain: earbuds < ₹2000 -> Only black -> Policy detour (COD limit) -> Increase budget up to ₹3000 -> Which is cheapest?
    t1 = svc.handle_turn(user_query="Show wireless earbuds under ₹2000", conversation_id="C-CHAIN", turn=1)
    assert t1.response.action == FinalAction.ANSWER

    t2 = svc.handle_turn(user_query="Only black", conversation_id="C-CHAIN", turn=2)
    assert t2.response.action == FinalAction.ANSWER
    assert any(op.op == ConstraintOp.ADD and op.field == "attr:colour" for op in t2.diagnostics.constraint_operations)

    # Independent policy question must NOT wipe out the wireless earbuds + black + <2000 shopping state
    t3_pol = svc.handle_turn(user_query="What is the Cash on Delivery limit?", conversation_id="C-CHAIN", turn=3)
    assert t3_pol.response.action == FinalAction.ANSWER
    assert "4.2" in t3_pol.response.cited_policy_sections
    assert t3_pol.diagnostics.topic_transition == TopicTransitionType.INDEPENDENT_POLICY_QUESTION
    assert t3_pol.state.active_sub_category == "Wireless Earbuds"

    t4_bud = svc.handle_turn(user_query="Increase budget up to ₹3000", conversation_id="C-CHAIN", turn=4)
    assert t4_bud.response.action == FinalAction.ANSWER
    assert t4_bud.state.active_budget.max_price_inr == 3000
    assert t4_bud.state.active_budget.max_price_inclusive is True

    t5_cheap = svc.handle_turn(user_query="Which is cheapest?", conversation_id="C-CHAIN", turn=5)
    assert t5_cheap.response.action == FinalAction.ANSWER
    assert len(t5_cheap.response.cited_product_ids) >= 1

    # Topic switch to Induction Cooktops resets colour=black and Wireless Earbuds
    t6_switch = svc.handle_turn(user_query="Show 1600 W induction cooktops", conversation_id="C-CHAIN", turn=6)
    assert t6_switch.diagnostics.topic_transition == TopicTransitionType.NEW_PRODUCT_SEARCH
    assert t6_switch.state.active_sub_category == "Induction Cooktops"
    assert not any(ac.key == "colour" for ac in t6_switch.state.active_hard_constraints.attribute_constraints)

    # 2. Pending clarification resolved by short reply ("black") without repeating price question
    c1 = svc.handle_turn(user_query="What is the price of Boltek CoralMini keyboard?", conversation_id="C-CLAR", turn=1)
    assert c1.response.action == FinalAction.CLARIFY
    assert c1.state.pending_clarification is not None
    assert set(c1.response.cited_product_ids) >= {"SKU-E3YCK1QG", "SKU-KEANVF3Y"}

    c2 = svc.handle_turn(user_query="black", conversation_id="C-CLAR", turn=2)
    assert c2.response.action == FinalAction.ANSWER
    assert c2.response.cited_product_ids == ["SKU-KEANVF3Y"]
    assert any(sp.product_id == "SKU-KEANVF3Y" and sp.price_inr == 649 for sp in c2.response.stated_prices)
    assert c2.state.pending_clarification is None
