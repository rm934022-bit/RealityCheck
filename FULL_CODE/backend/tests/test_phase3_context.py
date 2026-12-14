"""Phase 3 tests for context-dependent expressions, prior-state constraint updates, and unresolved pronouns."""

from __future__ import annotations

from app.intelligence.contracts import PreviousConversationState, QueryIntent
from app.intelligence.query_planner import QueryPlanner
from app.retrieval.contracts import AttributeConstraint, ProductConstraints


def test_pronoun_ordinal_and_dual_context_resolution_with_prior_state(phase3_planner: QueryPlanner) -> None:
    # Singular pronoun ('iska') resolves against active_product_ids
    prev_single = PreviousConversationState(
        active_product_ids=["SKU-008C8AQI"],
        prior_category="Apparel",
        prior_sub_category="Jackets",
    )
    p_iska = phase3_planner.plan("iska material kya hai?", previous_state=prev_single)
    assert p_iska.primary_intent == QueryIntent.FOLLOW_UP
    assert p_iska.hard_constraints.exact_product_id == "SKU-008C8AQI"
    assert any(not ref.is_unresolved and ref.resolved_product_ids == ["SKU-008C8AQI"] for ref in p_iska.context_references)

    # Ordinal selection ('the first one') resolves index 0 from candidate_product_ids
    prev_multi = PreviousConversationState(
        candidate_product_ids=["SKU-082C2TNO", "SKU-0DGV5V9K"],
        prior_sub_category="Yoga Mats",
    )
    p_first = phase3_planner.plan("What is the price of the first one?", previous_state=prev_multi)
    assert p_first.primary_intent == QueryIntent.FOLLOW_UP
    assert p_first.hard_constraints.exact_product_id == "SKU-082C2TNO"

    # Dual comparison ('dono ka warranty compare karo') builds 2 SKU comparison targets from candidate_product_ids
    prev_pair = PreviousConversationState(candidate_product_ids=["SKU-082HEL8O", "SKU-0AFIYF7O"])
    p_dono = phase3_planner.plan("dono ka warranty compare karo", previous_state=prev_pair)
    assert p_dono.primary_intent == QueryIntent.FOLLOW_UP
    assert QueryIntent.PRODUCT_COMPARISON in p_dono.secondary_intents
    assert p_dono.comparison is not None and len(p_dono.comparison.targets) == 2


def test_constraint_inheritance_replacement_and_unresolved_pronoun_ambiguity(phase3_planner: QueryPlanner) -> None:
    # Prior state: blue shirts under ₹1200 -> follow-up: "only black now" replaces colour=blue with colour=black and inherits sub_category + budget
    prev_search = PreviousConversationState(
        prior_sub_category="Shirts",
        prior_constraints=ProductConstraints(
            sub_category="Shirts",
            max_price_inr=1200,
            max_price_inclusive=False,
            attribute_constraints=[AttributeConstraint(key="colour", op="eq", value="blue")],
        ),
    )
    p_replace = phase3_planner.plan("only black now", previous_state=prev_search)
    assert p_replace.primary_intent == QueryIntent.FOLLOW_UP
    assert p_replace.hard_constraints.sub_category == "Shirts"
    assert p_replace.hard_constraints.max_price_inr == 1200
    colours_now = [ac.value for ac in p_replace.hard_constraints.attribute_constraints if ac.key == "colour"]
    assert colours_now == ["black"]
    assert "attr:colour" in p_replace.constraint_updates.replaced_fields
    assert "sub_category" in p_replace.constraint_updates.inherited_fields

    # Budget expansion ("budget badha do up to ₹3000") replaces max_price_inr while inheriting sub_category
    prev_bags = PreviousConversationState(
        prior_sub_category="Trolley Bags",
        prior_constraints=ProductConstraints(sub_category="Trolley Bags", max_price_inr=2000),
    )
    p_budget = phase3_planner.plan("budget badha do up to ₹3000", previous_state=prev_bags)
    assert p_budget.hard_constraints.sub_category == "Trolley Bags"
    assert p_budget.hard_constraints.max_price_inr == 3000
    assert p_budget.hard_constraints.max_price_inclusive is True

    # Without previous_state, anaphoric pronoun flags UNRESOLVED_CONTEXT_REFERENCE ambiguity
    p_unres = phase3_planner.plan("What is its warranty?", previous_state=None)
    assert p_unres.primary_intent == QueryIntent.FOLLOW_UP
    assert any(ref.is_unresolved for ref in p_unres.context_references)
    assert any(a.code == "UNRESOLVED_CONTEXT_REFERENCE" for a in p_unres.ambiguity_signals)
