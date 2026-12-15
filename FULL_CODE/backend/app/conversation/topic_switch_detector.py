"""TopicSwitchDetector distinguishing task continuation, refinements, policy detours, and new searches."""

from __future__ import annotations

import re

from app.conversation.contracts import ConversationState, TopicTransitionType
from app.intelligence.contracts import QueryIntent, QueryPlan

_EXPLICIT_RESET_RE = re.compile(
    r"\b(?:start\s+over|new\s+search|reset\s+(?:filters?|search|conversation)|forget\s+previous|naya\s+search)\b",
    re.IGNORECASE,
)


class TopicSwitchDetector:
    """Determines whether a new turn continues, modifies, selects from, pauses, or resets shopping context."""

    def detect(
        self,
        *,
        plan: QueryPlan,
        prior_state: ConversationState,
    ) -> TopicTransitionType:
        if prior_state.current_turn == 0:
            if plan.primary_intent == QueryIntent.POLICY_QUERY:
                return TopicTransitionType.INDEPENDENT_POLICY_QUESTION
            if plan.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY:
                return TopicTransitionType.PRODUCT_DEPENDENT_POLICY_QUESTION
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        if _EXPLICIT_RESET_RE.search(plan.normalized_query):
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        all_intents = {plan.primary_intent, *plan.secondary_intents}
        has_ctx_ref = bool(plan.context_references)
        has_same_brand_ref = any(r.reference_type == "same_brand_or_type" for r in plan.context_references)

        # 1. Policy queries: distinguish independent policy detour vs product-dependent policy question
        if plan.primary_intent in (QueryIntent.POLICY_QUERY, QueryIntent.PRODUCT_POLICY_QUERY) or (
            bool(plan.policy_topics) and QueryIntent.UNSUPPORTED_REQUEST not in all_intents
        ):
            has_prod_dep_topic = any(pt.product_dependent for pt in plan.policy_topics)
            names_entity = any(
                e.entity_type in ("product_id", "brand", "product_line") for e in plan.resolved_entities
            )
            names_cat = bool(plan.category_gate.matched_sub_categories or plan.category_gate.matched_categories)
            if has_ctx_ref or (has_prod_dep_topic and (names_entity or names_cat)):
                return TopicTransitionType.PRODUCT_DEPENDENT_POLICY_QUESTION
            return TopicTransitionType.INDEPENDENT_POLICY_QUESTION

        # 2. Pending clarification short reply (unless user explicitly requests a new search / filter modification)
        if prior_state.pending_clarification is not None:
            new_subs = set(plan.category_gate.matched_sub_categories)
            prior_sub = prior_state.active_sub_category
            # Switching to any explicit product subcategory that wasn't the open clarification subject starts a new search
            if new_subs and (prior_sub is None or prior_sub not in new_subs):
                return TopicTransitionType.NEW_PRODUCT_SEARCH
            if re.search(r"\b(?:show|dikhao|instead|aur\s+sast[aei]|more)\b", plan.normalized_query, re.IGNORECASE):
                return TopicTransitionType.REQUIREMENT_MODIFICATION
            return TopicTransitionType.CANDIDATE_SELECTION

        # 3. Explicit candidate selection via ordinal, pronoun, or relative price ("first one", "iska", "cheaper one")
        selection_ref_types = {"pronoun_singular", "pronoun_dual_or_plural", "ordinal_selection"}
        if any(r.reference_type in selection_ref_types for r in plan.context_references):
            return TopicTransitionType.CANDIDATE_SELECTION
        if any(r.reference_type == "relative_price_shift" for r in plan.context_references):
            if re.search(r"\b(?:the\s+cheaper\s+one|the\s+costlier\s+one|sast[aei]\s+wal[aei]|meh(?:e)?ng[aei]\s+wal[aei])\b", plan.normalized_query):
                return TopicTransitionType.CANDIDATE_SELECTION
            return TopicTransitionType.REQUIREMENT_MODIFICATION

        # 4. Detect clearly new product search (switched subcategory/category or named a fresh product line / SKU)
        new_subs = plan.category_gate.matched_sub_categories
        new_cats = plan.category_gate.matched_categories
        prior_sub = prior_state.active_sub_category
        prior_cat = prior_state.active_category

        if plan.category_gate.status == "unsupported_type":
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        # Explicit new SKU or product line unrelated to prior product line
        explicit_sku = next((e.canonical_value for e in plan.resolved_entities if e.entity_type == "product_id"), None)
        if explicit_sku and explicit_sku not in prior_state.displayed_product_ids and explicit_sku not in prior_state.active_product_ids:
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        explicit_lines = [e.canonical_value for e in plan.resolved_entities if e.entity_type == "product_line"]
        if explicit_lines and prior_state.active_product_line and prior_state.active_product_line not in explicit_lines and not has_ctx_ref:
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        if new_subs and prior_sub and prior_sub not in new_subs and not has_same_brand_ref:
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        if not new_subs and new_cats and prior_cat and prior_cat not in new_cats and not has_same_brand_ref:
            return TopicTransitionType.NEW_PRODUCT_SEARCH

        # If customer asks "same brand" with a new subcategory ("show backpacks from the same brand"), treat as modification keeping brand only
        if has_same_brand_ref:
            return TopicTransitionType.REQUIREMENT_MODIFICATION

        # 5. Requirement modification (adding/replacing/removing budget, colour, material, stock, exclusions)
        has_new_filter = (
            plan.hard_constraints.min_price_inr is not None
            or plan.hard_constraints.max_price_inr is not None
            or plan.hard_constraints.exact_price_inr is not None
            or plan.hard_constraints.orderable_only
            or bool(plan.hard_constraints.attribute_constraints)
            or bool(plan.exclusions)
            or bool(plan.soft_preferences)
            or any(r.reference_type in ("constraint_replacement", "budget_adjustment", "variant_refinement") for r in plan.context_references)
        )
        if has_new_filter:
            return TopicTransitionType.REQUIREMENT_MODIFICATION

        return TopicTransitionType.SAME_TASK_CONTINUATION
