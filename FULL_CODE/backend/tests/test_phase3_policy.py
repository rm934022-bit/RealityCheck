"""Phase 3 tests for 30-subsection PolicyTopicRegistry, product-dependent hygiene rules, and policy gaps."""

from __future__ import annotations

from app.intelligence.contracts import QueryIntent
from app.intelligence.policy_topic_registry import PolicyTopicRegistry
from app.intelligence.query_planner import QueryPlanner


def test_policy_topic_registry_covers_all_thirty_official_subsections() -> None:
    reg = PolicyTopicRegistry()
    stats = reg.stats()
    assert stats["covered_subsections"] == 30
    assert stats["total_topics"] >= 30


def test_fine_grained_policy_topic_distinctions_and_product_dependent_hygiene(phase3_planner: QueryPlanner) -> None:
    # Return window (1.1) vs Return eligibility (1.1) vs Free returns (1.2) vs Condition/shoebox (1.3) vs Refund (1.5)
    p_win = phase3_planner.plan("How many days do I have to return an order?")
    assert p_win.policy_topics[0].topic_id == "return_window"
    assert "1.1" in p_win.policy_topics[0].section_ids

    p_elig = phase3_planner.plan("Can I return a cotton shirt?")
    assert p_elig.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
    assert p_elig.policy_topics[0].topic_id == "return_eligibility"

    p_free_ret = phase3_planner.plan("Is there any restocking fee or return pickup charge?")
    assert "1.2" in p_free_ret.policy_topics[0].section_ids

    p_cond = phase3_planner.plan("Do I need the original shoebox to return running shoes?")
    assert p_cond.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
    assert "1.3" in p_cond.policy_topics[0].section_ids

    p_ref = phase3_planner.plan("How long does a COD refund take?")
    assert "1.5" in p_ref.policy_topics[0].section_ids

    # Free delivery vs Shipping charges (both 2.1, distinct topic IDs) vs Delivery timelines (2.2)
    assert phase3_planner.plan("When do I get free delivery?").policy_topics[0].topic_id == "free_delivery"
    assert phase3_planner.plan("What are the shipping charges?").policy_topics[0].topic_id == "shipping_charges"
    assert "2.2" in phase3_planner.plan("How many days does delivery take in metro cities?").policy_topics[0].section_ids

    # Cancellation before dispatch (5.1) vs after dispatch (5.2)
    p_c_before = phase3_planner.plan("Can I cancel my order before dispatch?")
    assert p_c_before.policy_topics[0].section_ids == ["5.1"]

    p_c_after = phase3_planner.plan("Mera order ship ho gaya hai, kya ab cancel ho sakta hai?")
    assert p_c_after.policy_topics[0].section_ids == ["5.2"]

    # Product-dependent hygiene promotion: Beauty/Lip Balm (6.1), Earbuds (6.2), Trimmer (6.3)
    p_lip = phase3_planner.plan("Glowveda GlideGo lip balm return hoga kya agar seal khol diya?")
    assert p_lip.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
    assert "6.1" in p_lip.policy_topics[0].section_ids

    p_ear = phase3_planner.plan("Can wireless earbuds be returned after breaking the hygiene seal?")
    assert p_ear.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
    assert "6.2" in p_ear.policy_topics[0].section_ids

    p_trim = phase3_planner.plan("Mistique VistaNeo trimmer use karne ke baad wapas ho sakta hai?")
    assert p_trim.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
    assert "6.3" in p_trim.policy_topics[0].section_ids


def test_policy_gap_detection_for_unmentioned_store_topics(phase3_planner: QueryPlanner) -> None:
    for gap_q in (
        "Do you offer no-cost EMI on appliances?",
        "How do I earn Saffron loyalty points?",
        "Can you gift wrap my order?",
    ):
        plan = phase3_planner.plan(gap_q)
        assert plan.primary_intent == QueryIntent.UNSUPPORTED_REQUEST, gap_q
        assert any(u.reason_code == "UNSUPPORTED_POLICY_TOPIC" for u in plan.unsupported_signals), gap_q
