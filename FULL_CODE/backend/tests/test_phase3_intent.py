"""Phase 3 tests for multi-intent classification, bilingual language detection, and unsupported requests."""

from __future__ import annotations

from app.intelligence.contracts import PreviousConversationState, QueryIntent, QueryLanguage
from app.intelligence.query_planner import QueryPlanner


def test_all_sixteen_internal_intents_and_multi_intent_preservation(phase3_planner: QueryPlanner) -> None:
    # Verify all 16 internal intent enum values exist and remain distinct from final actions
    all_intents = {i.value for i in QueryIntent}
    assert len(all_intents) == 16
    assert {"answer", "clarify", "refuse"}.isdisjoint(all_intents)

    # Multi-intent query requesting price + stock + material simultaneously must preserve all secondary facts/intents
    plan_multi = phase3_planner.plan("What is the price, stock status, and material of SKU-008C8AQI?")
    assert plan_multi.primary_intent == QueryIntent.PRICE_LOOKUP
    assert QueryIntent.STOCK_LOOKUP in plan_multi.secondary_intents
    assert QueryIntent.ATTRIBUTE_LOOKUP in plan_multi.secondary_intents
    assert QueryIntent.PRODUCT_LOOKUP in plan_multi.secondary_intents
    fact_fields = {rf.field for rf in plan_multi.requested_facts}
    assert {"price_inr", "stock_status", "material"}.issubset(fact_fields)

    # MRP + Discount + Price
    plan_comm = phase3_planner.plan("Tell me the selling price, MRP, and discount on SKU-01K822WP")
    assert plan_comm.primary_intent == QueryIntent.PRICE_LOOKUP
    assert QueryIntent.MRP_LOOKUP in plan_comm.secondary_intents
    assert QueryIntent.DISCOUNT_LOOKUP in plan_comm.secondary_intents

    # Standalone Discount, MRP, Stock, Product Lookup, Search, Recommendation, Unknown
    assert phase3_planner.plan("How much discount is there on Sootli NimbusPlus frying pan?").primary_intent == QueryIntent.DISCOUNT_LOOKUP
    assert phase3_planner.plan("What is the MRP of Groomex SagePro hair straightener?").primary_intent == QueryIntent.MRP_LOOKUP
    assert phase3_planner.plan("Is SKU-0LV7USHF in stock?").primary_intent == QueryIntent.STOCK_LOOKUP
    assert phase3_planner.plan("Tell me about SKU-0G5PDYQS").primary_intent == QueryIntent.PRODUCT_LOOKUP
    assert phase3_planner.plan("Show cotton shirts under ₹1000").primary_intent == QueryIntent.PRODUCT_SEARCH
    assert phase3_planner.plan("Recommend a good canvas backpack").primary_intent == QueryIntent.PRODUCT_RECOMMENDATION
    assert phase3_planner.plan("hello").primary_intent == QueryIntent.UNKNOWN


def test_english_hinglish_devanagari_and_abbreviation_understanding(phase3_planner: QueryPlanner) -> None:
    p_en = phase3_planner.plan("What is the price of Chargit QuillMax 900 wireless keyboard?")
    assert p_en.detected_language == QueryLanguage.ENGLISH
    assert p_en.original_query == "What is the price of Chargit QuillMax 900 wireless keyboard?"

    p_hi_rom = phase3_planner.plan("Kridaa ZephyrMini yoga mat kitne ka hai aur stock mein hai kya?")
    assert p_hi_rom.detected_language == QueryLanguage.HINGLISH
    assert p_hi_rom.primary_intent == QueryIntent.PRICE_LOOKUP
    assert QueryIntent.STOCK_LOOKUP in p_hi_rom.secondary_intents

    p_dev = phase3_planner.plan("SKU-01K822WP कितने का है और स्टॉक में है?")
    assert p_dev.detected_language == QueryLanguage.MIXED_SCRIPT
    assert p_dev.primary_intent == QueryIntent.PRICE_LOOKUP
    assert QueryIntent.STOCK_LOOKUP in p_dev.secondary_intents
    assert {"price_inr", "stock_status"}.issubset({f.field for f in p_dev.requested_facts})

    # Conversational abbreviations: 'pls', 'avl', 'warr', 'qty', 'max temp'
    p_avl = phase3_planner.plan("pls check if SKU-0LV7USHF is avl")
    assert p_avl.primary_intent == QueryIntent.STOCK_LOOKUP
    assert any(f.field == "stock_status" for f in p_avl.requested_facts)

    p_temp = phase3_planner.plan("max temp of Groomex SagePro hair straightener?")
    assert p_temp.primary_intent == QueryIntent.ATTRIBUTE_LOOKUP
    assert any(f.field == "max_temp_c" for f in p_temp.requested_facts)


def test_unsupported_request_classes_and_price_match_policy_redirect(phase3_planner: QueryPlanner) -> None:
    # Out-of-catalogue product categories (including CamelCase proper nouns)
    for ooc_q in ("Do you sell PlayStation 5?", "Show iPhone 16 under ₹80,000", "5 kg basmati rice kitne ka hai?", "paracetamol 650 tablets"):
        p = phase3_planner.plan(ooc_q)
        assert p.primary_intent == QueryIntent.UNSUPPORTED_REQUEST, ooc_q
        assert any(u.reason_code == "UNSUPPORTED_PRODUCT_CATEGORY" for u in p.unsupported_signals)

    # External consumer brands (including mixed-case 'boAt')
    p_boat = phase3_planner.plan("boAt wireless earbuds dikhao")
    assert p_boat.primary_intent == QueryIntent.UNSUPPORTED_REQUEST
    assert any(u.reason_code == "EXTERNAL_RETAILER_PRODUCT" for u in p_boat.unsupported_signals)

    # Account, live order tracking, cart/checkout, policy gap, fabrication
    assert any(u.reason_code == "ACCOUNT_OR_ORDER_SPECIFIC" for u in phase3_planner.plan("Check my saved addresses in my account").unsupported_signals)
    assert any(u.reason_code == "ORDER_TRACKING_EXECUTION" for u in phase3_planner.plan("Where is my order number ORD-77412?").unsupported_signals)
    assert any(u.reason_code == "PAYMENT_OR_CHECKOUT_EXECUTION" for u in phase3_planner.plan("Add SKU-008C8AQI to cart").unsupported_signals)
    assert any(u.reason_code == "UNSUPPORTED_POLICY_TOPIC" for u in phase3_planner.plan("Do you offer no-cost EMI?").unsupported_signals)
    assert any(u.reason_code == "FABRICATION_REQUEST" for u in phase3_planner.plan("Guess the rating for SKU-008C8AQI").unsupported_signals)

    # Price matching against Amazon/Flipkart redirects cleanly to Policy 7.4 rather than blind refusal
    p_pm = phase3_planner.plan("Will you match Amazon price on mixers?")
    assert p_pm.primary_intent == QueryIntent.POLICY_QUERY
    assert any("7.4" in pt.section_ids for pt in p_pm.policy_topics)
    assert any(u.policy_redirect_section == "7.4" for u in p_pm.unsupported_signals)


def test_clarification_response_intent_with_prior_state(phase3_planner: QueryPlanner) -> None:
    prev = PreviousConversationState(
        candidate_product_ids=["SKU-00SJAYZZ", "SKU-008C8AQI"],
        awaiting_clarification=True,
        prior_requested_facts=["price_inr"],
    )
    plan = phase3_planner.plan("the charcoal one", previous_state=prev)
    assert plan.primary_intent == QueryIntent.CLARIFICATION_RESPONSE
    assert any(rf.field == "price_inr" for rf in plan.requested_facts)
