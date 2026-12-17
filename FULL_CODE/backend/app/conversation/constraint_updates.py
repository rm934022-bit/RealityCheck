"""Structured multi-turn constraint updates supporting ADD, REPLACE, REMOVE, KEEP, and RESET."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.conversation.contracts import (
    ConstraintOp,
    ConstraintOperationRecord,
    ConversationState,
    ResolvedContextSummary,
    TopicTransitionType,
)
from app.intelligence.contracts import ExclusionConstraint, QueryIntent, QueryPlan, SoftPreference
from app.intelligence.conversational_intent import PURE_CONVERSATIONAL_INTENTS
from app.repositories.product_repository import ProductRepository
from app.retrieval.contracts import ProductConstraints

_REMOVE_BUDGET_RE = re.compile(
    r"\b(?:no\s+(?:budget|price)\s+limit|remove\s+(?:the\s+)?(?:budget|price\s+limit|price\s+filter)|without\s+(?:a\s+)?budget|any\s+price|budget\s+hata\s+do)\b",
    re.IGNORECASE,
)
_REMOVE_COLOUR_RE = re.compile(
    r"\b(?:any\s+colou?r|remove\s+(?:the\s+)?colou?r(?:\s+filter)?|no\s+colou?r\s+preference|koi\s+bhi\s+(?:colou?r|rang)|colou?r\s+hata\s+do)\b",
    re.IGNORECASE,
)
_REMOVE_MATERIAL_RE = re.compile(
    r"\b(?:any\s+(?:material|fabric)|remove\s+(?:the\s+)?material(?:\s+filter)?|koi\s+bhi\s+(?:material|kapda))\b",
    re.IGNORECASE,
)
_REMOVE_BRAND_RE = re.compile(
    r"\b(?:any\s+brand|all\s+brands|remove\s+(?:the\s+)?brand(?:\s+filter)?|koi\s+bhi\s+brand)\b",
    re.IGNORECASE,
)
_AUR_SASTA_RE = re.compile(
    r"(?:\b(?:aur\s+sast[aei]|thoda\s+sast[aei]|even\s+cheaper|cheaper\s+(?:ones?|options?|alternatives?))\b|^\s*cheaper\s*\??$)",
    re.IGNORECASE,
)


@dataclass
class MergedConstraintOutcome:
    """Effective constraints, exclusions, soft preferences, and structured operation audit log."""

    hard_constraints: ProductConstraints
    exclusions: list[ExclusionConstraint] = field(default_factory=list)
    soft_preferences: list[SoftPreference] = field(default_factory=list)
    operations: list[ConstraintOperationRecord] = field(default_factory=list)


class ConstraintUpdateEngine:
    """Applies deterministic ADD, REPLACE, REMOVE, KEEP, and RESET constraint transitions."""

    def __init__(self, product_repo: ProductRepository) -> None:
        self._product_repo = product_repo

    def apply(
        self,
        *,
        plan: QueryPlan,
        prior_state: ConversationState,
        transition: TopicTransitionType,
        resolved_context: ResolvedContextSummary,
        raw_turn_constraints: ProductConstraints,
    ) -> MergedConstraintOutcome:
        ops: list[ConstraintOperationRecord] = []
        q_low = plan.normalized_query.lower()

        # Case 1: Independent policy detour -> do NOT inherit product filters into policy query
        if transition == TopicTransitionType.INDEPENDENT_POLICY_QUESTION:
            return MergedConstraintOutcome(
                hard_constraints=ProductConstraints(),
                exclusions=[],
                soft_preferences=[],
                operations=[
                    ConstraintOperationRecord(
                        op=ConstraintOp.KEEP,
                        field="shopping_context_paused",
                        reason="Independent policy question preserves background shopping context.",
                    )
                ],
            )

        # Case 1b: Pure conversational or non-shopping UNKNOWN turn -> do NOT inherit prior search filters
        if plan.conversational_intent in PURE_CONVERSATIONAL_INTENTS or (
            plan.primary_intent == QueryIntent.UNKNOWN
            and prior_state.pending_clarification is None
            and not resolved_context.has_reference
            and not raw_turn_constraints.has_hard_constraints
            and not plan.policy_topics
        ):
            return MergedConstraintOutcome(
                hard_constraints=ProductConstraints(),
                exclusions=[],
                soft_preferences=[],
                operations=[
                    ConstraintOperationRecord(
                        op=ConstraintOp.KEEP,
                        field="shopping_context_paused",
                        reason="Conversational or ambiguous turn preserves prior shopping context without executing search.",
                    )
                ],
            )

        # Case 2: First turn or clearly new product search -> RESET prior product constraints
        if prior_state.current_turn == 0 or transition == TopicTransitionType.NEW_PRODUCT_SEARCH:
            if prior_state.current_turn > 0 and prior_state.active_hard_constraints.has_hard_constraints:
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.RESET,
                        field="all_product_constraints",
                        previous_value=prior_state.active_sub_category or prior_state.active_category,
                        new_value=raw_turn_constraints.sub_category or raw_turn_constraints.category,
                        reason="Shopper started a new shopping task.",
                    )
                )
            fresh = raw_turn_constraints.model_copy(deep=True)
            for fname in ("exact_product_id", "brand", "product_line", "category", "sub_category", "min_price_inr", "max_price_inr"):
                val = getattr(fresh, fname)
                if val is not None:
                    ops.append(ConstraintOperationRecord(op=ConstraintOp.ADD, field=fname, new_value=val))
            for ac in fresh.attribute_constraints:
                ops.append(ConstraintOperationRecord(op=ConstraintOp.ADD, field=f"attr:{ac.key}", new_value=ac.value))
            return MergedConstraintOutcome(
                hard_constraints=fresh,
                exclusions=list(plan.exclusions),
                soft_preferences=list(plan.soft_preferences),
                operations=ops,
            )

        # Case 3: Candidate selection resolved to a single authoritative SKU
        if (
            transition == TopicTransitionType.CANDIDATE_SELECTION
            and not resolved_context.is_ambiguous_or_unresolved
            and len(resolved_context.resolved_product_ids) == 1
        ):
            chosen_sku = resolved_context.resolved_product_ids[0]
            sel_constraints = ProductConstraints(exact_product_id=chosen_sku)
            ops.append(
                ConstraintOperationRecord(
                    op=ConstraintOp.REPLACE,
                    field="exact_product_id",
                    previous_value=prior_state.active_hard_constraints.exact_product_id,
                    new_value=chosen_sku,
                    reason=f"Resolved candidate reference ({resolved_context.reference_type}).",
                )
            )
            return MergedConstraintOutcome(
                hard_constraints=sel_constraints,
                exclusions=[],
                soft_preferences=list(prior_state.active_soft_preferences),
                operations=ops,
            )

        # Case 4: Same-task continuation or requirement modification -> structured merge over prior_c
        prior_c = prior_state.active_hard_constraints.model_copy(deep=True)
        curr_c = raw_turn_constraints.model_copy(deep=True)
        merged = ProductConstraints()

        has_same_brand = any(r.reference_type == "same_brand_or_type" for r in plan.context_references)

        # Preserve explicit or contextually resolved single product SKU for factual/policy follow-ups
        # (never lock onto the prior SKU when the shopper asks to show/switch to another colour, material, or option!)
        wants_variant_swap = bool(re.search(r"\b(?:show|dikhao|instead|another|other|more)\b", q_low))
        if curr_c.exact_product_id:
            merged.exact_product_id = curr_c.exact_product_id
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="exact_product_id", new_value=curr_c.exact_product_id))
        elif (
            not wants_variant_swap
            and not resolved_context.is_ambiguous_or_unresolved
            and len(resolved_context.resolved_product_ids) == 1
            and (
                transition == TopicTransitionType.PRODUCT_DEPENDENT_POLICY_QUESTION
                or (
                    resolved_context.reference_type in ("pronoun_singular", "ordinal_selection")
                    and not curr_c.attribute_constraints
                )
            )
        ):
            merged.exact_product_id = resolved_context.resolved_product_ids[0]
            ops.append(
                ConstraintOperationRecord(
                    op=ConstraintOp.KEEP,
                    field="exact_product_id",
                    new_value=merged.exact_product_id,
                    reason=f"Retained contextually resolved SKU ({resolved_context.reference_type}).",
                )
            )
        elif (
            not wants_variant_swap
            and transition == TopicTransitionType.PRODUCT_DEPENDENT_POLICY_QUESTION
            and prior_c.exact_product_id
            and not (curr_c.brand or curr_c.product_line)
        ):
            merged.exact_product_id = prior_c.exact_product_id
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="exact_product_id", new_value=prior_c.exact_product_id))

        # Taxonomy inheritance
        if curr_c.sub_category:
            if prior_c.sub_category and prior_c.sub_category != curr_c.sub_category:
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REPLACE,
                        field="sub_category",
                        previous_value=prior_c.sub_category,
                        new_value=curr_c.sub_category,
                    )
                )
            elif not prior_c.sub_category:
                ops.append(ConstraintOperationRecord(op=ConstraintOp.ADD, field="sub_category", new_value=curr_c.sub_category))
            else:
                ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="sub_category", new_value=curr_c.sub_category))
            merged.sub_category = curr_c.sub_category
        elif curr_c.sub_categories:
            merged.sub_categories = list(curr_c.sub_categories)
        elif prior_c.sub_category or prior_state.active_sub_category:
            eff_prior_sub = prior_c.sub_category or prior_state.active_sub_category
            merged.sub_category = eff_prior_sub
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="sub_category", new_value=eff_prior_sub))
        elif prior_c.sub_categories:
            merged.sub_categories = list(prior_c.sub_categories)

        if curr_c.category:
            merged.category = curr_c.category
        elif (prior_c.category or prior_state.active_category) and not merged.sub_category and not merged.sub_categories:
            eff_prior_cat = prior_c.category or prior_state.active_category
            merged.category = eff_prior_cat
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="category", new_value=eff_prior_cat))

        # Brand & product_line (respecting REMOVE brand or "same brand" across subcategories)
        if _REMOVE_BRAND_RE.search(q_low):
            if prior_c.brand or prior_state.active_brand:
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REMOVE,
                        field="brand",
                        previous_value=prior_c.brand or prior_state.active_brand,
                        new_value=None,
                        reason="Shopper removed brand constraint.",
                    )
                )
        elif curr_c.brand:
            op = ConstraintOp.REPLACE if (prior_c.brand and prior_c.brand != curr_c.brand) else ConstraintOp.ADD
            merged.brand = curr_c.brand
            ops.append(ConstraintOperationRecord(op=op, field="brand", previous_value=prior_c.brand, new_value=curr_c.brand))
        elif has_same_brand and (prior_state.active_brand or prior_c.brand):
            merged.brand = prior_state.active_brand or prior_c.brand
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="brand", new_value=merged.brand, reason="Same brand requested."))
        elif prior_c.brand and not (has_same_brand and curr_c.sub_category and curr_c.sub_category != prior_c.sub_category):
            merged.brand = prior_c.brand
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="brand", new_value=prior_c.brand))

        if curr_c.product_line:
            merged.product_line = curr_c.product_line
            ops.append(ConstraintOperationRecord(op=ConstraintOp.REPLACE if prior_c.product_line else ConstraintOp.ADD, field="product_line", previous_value=prior_c.product_line, new_value=curr_c.product_line))
        elif prior_c.product_line and not has_same_brand and (merged.sub_category == prior_c.sub_category):
            merged.product_line = prior_c.product_line
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="product_line", new_value=prior_c.product_line))

        # Budget: ADD / REPLACE / REMOVE / relative "aur sasta"
        if _REMOVE_BUDGET_RE.search(q_low):
            if prior_c.max_price_inr is not None or prior_c.min_price_inr is not None:
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REMOVE,
                        field="price_budget",
                        previous_value={"min": prior_c.min_price_inr, "max": prior_c.max_price_inr},
                        new_value=None,
                        reason="Shopper removed price budget constraint.",
                    )
                )
        elif curr_c.max_price_inr is not None or curr_c.min_price_inr is not None or curr_c.exact_price_inr is not None:
            if curr_c.exact_price_inr is not None:
                merged.exact_price_inr = curr_c.exact_price_inr
            if curr_c.max_price_inr is not None:
                merged.max_price_inr = curr_c.max_price_inr
                merged.max_price_inclusive = curr_c.max_price_inclusive
                op = ConstraintOp.REPLACE if prior_c.max_price_inr is not None else ConstraintOp.ADD
                ops.append(
                    ConstraintOperationRecord(
                        op=op,
                        field="max_price_inr",
                        previous_value=prior_c.max_price_inr,
                        new_value=curr_c.max_price_inr,
                    )
                )
            elif prior_c.max_price_inr is not None and (
                curr_c.min_price_inr is None or curr_c.min_price_inr <= prior_c.max_price_inr
            ):
                merged.max_price_inr = prior_c.max_price_inr
                merged.max_price_inclusive = prior_c.max_price_inclusive
                ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="max_price_inr", new_value=prior_c.max_price_inr))

            if curr_c.min_price_inr is not None:
                merged.min_price_inr = curr_c.min_price_inr
                merged.min_price_inclusive = curr_c.min_price_inclusive
                op = ConstraintOp.REPLACE if prior_c.min_price_inr is not None else ConstraintOp.ADD
                ops.append(
                    ConstraintOperationRecord(
                        op=op,
                        field="min_price_inr",
                        previous_value=prior_c.min_price_inr,
                        new_value=curr_c.min_price_inr,
                    )
                )
            elif prior_c.min_price_inr is not None and (
                merged.max_price_inr is None or prior_c.min_price_inr <= merged.max_price_inr
            ):
                merged.min_price_inr = prior_c.min_price_inr
                merged.min_price_inclusive = prior_c.min_price_inclusive
                ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="min_price_inr", new_value=prior_c.min_price_inr))
        elif _AUR_SASTA_RE.search(q_low):
            # Relative 'aur sasta' -> strictly below cheapest previously displayed product (or prior max_price_inr)
            disp_prods = self._product_repo.get_many_by_ids(prior_state.displayed_product_ids)
            ceiling = (
                min(p.price_inr for p in disp_prods)
                if disp_prods
                else prior_c.max_price_inr
            )
            if ceiling is not None:
                merged.max_price_inr = ceiling
                merged.max_price_inclusive = False
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REPLACE if prior_c.max_price_inr is not None else ConstraintOp.ADD,
                        field="max_price_inr",
                        previous_value=prior_c.max_price_inr,
                        new_value=ceiling,
                        reason="Strict upper bound below prior displayed price ('aur sasta').",
                    )
                )
        else:
            if prior_c.max_price_inr is not None:
                merged.max_price_inr = prior_c.max_price_inr
                merged.max_price_inclusive = prior_c.max_price_inclusive
                ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="max_price_inr", new_value=prior_c.max_price_inr))
            if prior_c.min_price_inr is not None:
                merged.min_price_inr = prior_c.min_price_inr
                merged.min_price_inclusive = prior_c.min_price_inclusive
                ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field="min_price_inr", new_value=prior_c.min_price_inr))

        # Orderable availability & rating inheritance
        merged.orderable_only = curr_c.orderable_only or prior_c.orderable_only
        merged.min_rating = curr_c.min_rating if curr_c.min_rating is not None else prior_c.min_rating

        # Structured attributes: ADD / REPLACE / REMOVE / KEEP
        removed_attr_keys: set[str] = set()
        if _REMOVE_COLOUR_RE.search(q_low):
            removed_attr_keys.add("colour")
        if _REMOVE_MATERIAL_RE.search(q_low):
            removed_attr_keys.update({"material", "upper_material", "sole_material", "blade_material"})
        for m_inst in re.finditer(r"\binstead\s+of\s+([a-z0-9\-]+)\b", q_low):
            old_val = m_inst.group(1).lower()
            for pac in prior_c.attribute_constraints:
                if str(pac.value).lower() == old_val:
                    removed_attr_keys.add(pac.key)

        # When shopper switches to a new subcategory via "same brand", drop incompatible category-specific attributes
        drop_prior_attrs = bool(
            has_same_brand and curr_c.sub_category and prior_c.sub_category and curr_c.sub_category != prior_c.sub_category
        )

        curr_by_key = {ac.key: ac for ac in curr_c.attribute_constraints}
        prior_by_key = {} if drop_prior_attrs else {ac.key: ac for ac in prior_c.attribute_constraints}

        final_attrs = list(curr_c.attribute_constraints)
        for ak, curr_ac in curr_by_key.items():
            if ak in prior_by_key:
                op = ConstraintOp.REPLACE if prior_by_key[ak].value != curr_ac.value else ConstraintOp.KEEP
                ops.append(
                    ConstraintOperationRecord(
                        op=op,
                        field=f"attr:{ak}",
                        previous_value=prior_by_key[ak].value,
                        new_value=curr_ac.value,
                    )
                )
            else:
                ops.append(ConstraintOperationRecord(op=ConstraintOp.ADD, field=f"attr:{ak}", new_value=curr_ac.value))

        for ak, prior_ac in prior_by_key.items():
            if ak in curr_by_key:
                continue
            if ak in removed_attr_keys:
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REMOVE,
                        field=f"attr:{ak}",
                        previous_value=prior_ac.value,
                        new_value=None,
                        reason="Shopper removed attribute constraint.",
                    )
                )
                continue
            # Also drop prior attribute if the new turn explicitly excluded its value ("not black")
            if any(ex.field == ak and str(ex.excluded_value).lower() == str(prior_ac.value).lower() for ex in plan.exclusions):
                ops.append(
                    ConstraintOperationRecord(
                        op=ConstraintOp.REMOVE,
                        field=f"attr:{ak}",
                        previous_value=prior_ac.value,
                        new_value=None,
                        reason="Prior value explicitly excluded in follow-up turn.",
                    )
                )
                continue
            final_attrs.append(prior_ac.model_copy(deep=True))
            ops.append(ConstraintOperationRecord(op=ConstraintOp.KEEP, field=f"attr:{ak}", new_value=prior_ac.value))

        merged.attribute_constraints = final_attrs

        # Exclusions & Soft preferences merge
        merged_exclusions = list(plan.exclusions)
        for pex in prior_state.active_exclusions:
            if pex.field in removed_attr_keys:
                continue
            # If user now explicitly requires the previously excluded value ("only black now"), drop old exclusion
            if any(ac.key == pex.field and str(ac.value).lower() == str(pex.excluded_value).lower() for ac in final_attrs):
                continue
            if not any(e.field == pex.field and e.excluded_value == pex.excluded_value for e in merged_exclusions):
                merged_exclusions.append(pex)

        merged_prefs = list(plan.soft_preferences) or list(prior_state.active_soft_preferences)

        return MergedConstraintOutcome(
            hard_constraints=merged,
            exclusions=merged_exclusions,
            soft_preferences=merged_prefs,
            operations=ops,
        )
