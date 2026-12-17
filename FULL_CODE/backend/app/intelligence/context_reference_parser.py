"""ContextReferenceParser detecting anaphoric pronouns, ordinals, and constraint updates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.intelligence.contracts import (
    ConstraintUpdateSummary,
    ContextReference,
    PreviousConversationState,
)
from app.retrieval.contracts import CategoryGateSignal, ProductConstraints, ResolvedEntity

_ORDINAL_MAP: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"\b(?:the\s+first\s+one|first\s+one|1st\s+one|pehl[aei]\s+wal[aei])\b", re.IGNORECASE), 0),
    (re.compile(r"\b(?:the\s+second\s+one|second\s+one|2nd\s+one|doosr[aei]\s+wal[aei]|dusr[aei]\s+wal[aei])\b", re.IGNORECASE), 1),
    (re.compile(r"\b(?:the\s+third\s+one|third\s+one|3rd\s+one|teesr[aei]\s+wal[aei])\b", re.IGNORECASE), 2),
    (re.compile(r"\b(?:the\s+last\s+one|last\s+one|aakhri\s+wal[aei])\b", re.IGNORECASE), -1),
)

_SINGULAR_PRONOUN_RE = re.compile(
    r"(?:\b(?:this\s+one|that\s+one|iska|iske|iski|uska|uske|uski|isme|usme|wahi|wohi|ye\s+wal[aei]|wo\s+wal[aei]|is\s+it|does\s+it|does\s+this|has\s+it|will\s+it|"
    r"(?:this|that)\s+(?:speaker|earbuds?|earphones?|bottle|bag|backpack|shirt|t\-shirt|kurta|shoes?|sneakers?|kettle|trimmer|charger|product|item)|"
    r"its\s+(?:price|mrp|discount|warranty|material|colour|color|size|sizes|stock|weight|capacity|rating|wattage|power))\b"
    r"|\b(?:order|buy|purchase|return|exchange|cancel|check|deliver|ship)\s+(?:this|that|it)\b"
    r"|\b(?:this|that)\s+right\s+now\b)",
    re.IGNORECASE,
)
_DUAL_PLURAL_PRONOUN_RE = re.compile(
    r"\b(?:both\s+of\s+them|these\s+two|both\s+options|in\s+dono|ye\s+dono|dono\s+ka|dono\s+me)\b",
    re.IGNORECASE,
)
_RELATIVE_PRICE_RE = re.compile(
    r"(?:\b(?:the\s+cheaper\s+one|the\s+costlier\s+one|aur\s+sast[aei]|even\s+cheaper|cheaper\s+(?:ones?|options?|alternatives?))\b"
    r"|(?<!sabse\s)\b(?:sast[aei]\s+wal[aei]|meh(?:e)?ng[aei]\s+wal[aei])\b"
    r"|^\s*cheaper\s*\??$)",
    re.IGNORECASE,
)
_PAGINATION_MORE_RE = re.compile(
    r"^(?:show\s+more|more(?:\s+(?:options?|results?|products?|items?|ones?))?|next(?:\s+page)?|any\s+other\s+(?:options?|ones?)|other\s+options?|aur\s+(?:dikhao|batao|options?))\s*\??$",
    re.IGNORECASE,
)
_SHOW_OR_SWAP_RE = re.compile(r"\b(?:show|dikhao|instead|more|other|another|cheaper|even\s+cheaper)\b", re.IGNORECASE)
_SAME_BRAND_TYPE_RE = re.compile(
    r"\b(?:same\s+brand|same\s+model|same\s+company|usi\s+brand\s+ka)\b",
    re.IGNORECASE,
)
_BUDGET_ADJUST_RE = re.compile(
    r"\b(?:budget\s+badha|increase\s+(?:the\s+)?budget|raise\s+(?:the\s+)?budget|budget\s+kam\s+kar|lower\s+(?:the\s+)?budget)\b",
    re.IGNORECASE,
)
_REPLACEMENT_CUE_RE = re.compile(
    r"\b(?:only\s+[a-z]+\s+now|ab\s+sirf\s+[a-z]+|instead\s+of\s+[a-z]+)\b",
    re.IGNORECASE,
)


@dataclass
class ContextParseOutcome:
    """Resolved/unresolved context references plus merged constraints and update audit trail."""

    references: list[ContextReference] = field(default_factory=list)
    merged_constraints: ProductConstraints = field(default_factory=ProductConstraints)
    updates: ConstraintUpdateSummary = field(default_factory=ConstraintUpdateSummary)
    inherited_requested_facts: list[str] = field(default_factory=list)


class ContextReferenceParser:
    """Detects turn-dependent references and computes constraint inheritance/replacement diffs."""

    def parse_and_merge(
        self,
        *,
        normalized_query: str,
        current_constraints: ProductConstraints,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        previous_state: PreviousConversationState | None,
        has_policy_topic: bool = False,
        has_refinement_signals: bool = False,
    ) -> ContextParseOutcome:
        refs: list[ContextReference] = []
        merged = current_constraints.model_copy(deep=True)
        updates = ConstraintUpdateSummary()
        inherited_facts: list[str] = []

        if not normalized_query:
            return ContextParseOutcome(merged_constraints=merged)

        # Standalone anaphoric superlative/pronoun ("the cheapest one", "first one") with no prior state or category
        has_any_identity = bool(
            category_gate.matched_sub_categories
            or category_gate.matched_categories
            or any(e.entity_type in ("product_id", "brand", "product_line") for e in resolved_entities)
        )
        if previous_state is None and not has_any_identity:
            anaph_m = re.search(r"\b(?:cheapest\s+one|most\s+expensive\s+one|this\s+one|that\s+one)\b", normalized_query)
            if anaph_m:
                refs.append(
                    ContextReference(
                        reference_type="pronoun_singular",
                        matched_span=anaph_m.group(0),
                        resolved_product_ids=[],
                        is_unresolved=True,
                    )
                )
                return ContextParseOutcome(refs, merged, updates, inherited_facts)

        candidates = (
            (previous_state.candidate_product_ids or previous_state.active_product_ids)
            if previous_state is not None
            else []
        )
        active_ids = previous_state.active_product_ids if previous_state is not None else []

        # 1. Ordinal selection ("the first one", "2nd one")
        for rx, idx in _ORDINAL_MAP:
            m = rx.search(normalized_query)
            if m:
                chosen_ids: list[str] = []
                unresolved = True
                if candidates:
                    if idx == -1:
                        chosen_ids = [candidates[-1]]
                        unresolved = False
                    elif 0 <= idx < len(candidates):
                        chosen_ids = [candidates[idx]]
                        unresolved = False
                refs.append(
                    ContextReference(
                        reference_type="ordinal_selection",
                        matched_span=m.group(0),
                        ordinal_index=idx,
                        resolved_product_ids=chosen_ids,
                        is_unresolved=unresolved,
                    )
                )
                if len(chosen_ids) == 1 and merged.exact_product_id is None:
                    merged.exact_product_id = chosen_ids[0]

        # 2. Dual/plural pronouns ("both of them", "in dono")
        dm = _DUAL_PLURAL_PRONOUN_RE.search(normalized_query)
        if dm:
            pool = candidates[:2] if len(candidates) >= 2 else []
            refs.append(
                ContextReference(
                    reference_type="pronoun_dual_or_plural",
                    matched_span=dm.group(0),
                    resolved_product_ids=pool,
                    is_unresolved=(len(pool) < 2),
                )
            )

        # 3. Singular pronouns ("this one", "iska", "wahi", "that speaker") when no explicit SKU/brand+line in current query
        has_explicit_entity = any(
            e.entity_type in ("product_id", "brand", "product_line") for e in resolved_entities
        )
        sm = _SINGULAR_PRONOUN_RE.search(normalized_query)
        has_in_sentence_category = bool(
            category_gate.matched_sub_categories or category_gate.matched_categories
        )
        # If query is a standalone or in-sentence policy question (e.g. "shampoo ... can I return it?" or
        # "Suppose I pay via COD for ₹4500, is it allowed?") without referring to a specific product SKU,
        # treat "is it" / in-category "it" as policy/sentence anaphora, not unresolved prior-conversation SKU!
        skip_intra_sentence_policy_pronoun = bool(
            has_policy_topic
            and len(active_ids) != 1
            and not re.search(r"\b(?:this\s+one|that\s+one|wahi|wohi|does\s+this)\b", normalized_query)
            and (
                has_in_sentence_category
                or (previous_state is None and sm is not None and sm.group(0).lower() == "is it")
            )
        )
        if sm and not has_explicit_entity and not skip_intra_sentence_policy_pronoun:
            target = active_ids[:1] if len(active_ids) == 1 else (candidates[:1] if len(candidates) == 1 else [])
            refs.append(
                ContextReference(
                    reference_type="pronoun_singular",
                    matched_span=sm.group(0),
                    resolved_product_ids=target,
                    is_unresolved=(len(target) == 0),
                )
            )
            if len(target) == 1 and merged.exact_product_id is None:
                merged.exact_product_id = target[0]

        # 4. Relative price shift ("the cheaper one", "aur sasta") — avoid triggering on first-turn category browse ("hairdryers saste wale dikhao")
        pm = _RELATIVE_PRICE_RE.search(normalized_query)
        is_first_turn_category_browse = bool(
            previous_state is None
            and has_in_sentence_category
            and not re.search(r"\b(?:the\s+cheaper\s+one|the\s+costlier\s+one|aur\s+sast[aei])\b", normalized_query)
        )
        if pm and not is_first_turn_category_browse:
            refs.append(
                ContextReference(
                    reference_type="relative_price_shift",
                    matched_span=pm.group(0),
                    resolved_product_ids=candidates,
                    is_unresolved=(previous_state is None),
                )
            )

        # 5. Same brand / model reference
        bm = _SAME_BRAND_TYPE_RE.search(normalized_query)
        if bm:
            has_prior_brand = bool(
                previous_state and (previous_state.prior_brand or (previous_state.prior_constraints and previous_state.prior_constraints.brand))
            )
            refs.append(
                ContextReference(
                    reference_type="same_brand_or_type",
                    matched_span=bm.group(0),
                    resolved_product_ids=[],
                    is_unresolved=not has_prior_brand,
                )
            )

        # 6. Budget adjustment ("budget badha do", "increase budget")
        bam = _BUDGET_ADJUST_RE.search(normalized_query)
        if bam:
            has_new_budget = merged.max_price_inr is not None or merged.min_price_inr is not None
            refs.append(
                ContextReference(
                    reference_type="budget_adjustment",
                    matched_span=bam.group(0),
                    resolved_product_ids=[],
                    is_unresolved=(previous_state is None or not has_new_budget),
                )
            )

        # 7. Constraint replacement cues ("only black now", "instead of blue")
        rcm = _REPLACEMENT_CUE_RE.search(normalized_query)
        if rcm:
            refs.append(
                ContextReference(
                    reference_type="constraint_replacement",
                    matched_span=rcm.group(0),
                    resolved_product_ids=[],
                    is_unresolved=(previous_state is None),
                )
            )

        # 8. Merge with PreviousConversationState ONLY when the turn expresses genuine continuation/refinement signals
        # (prevents non-shopping turns like "hi" / "hello" from inheriting prior product searches!).
        has_curr_head_noun = bool(category_gate.matched_sub_categories or category_gate.matched_categories)
        is_pagination_more = bool(_PAGINATION_MORE_RE.search(normalized_query))
        should_continue_prior = bool(
            previous_state is not None
            and (
                previous_state.awaiting_clarification
                or has_curr_head_noun
                or has_explicit_entity
                or bool(refs)
                or has_policy_topic
                or current_constraints.has_hard_constraints
                or has_refinement_signals
                or is_pagination_more
            )
        )
        if previous_state is not None and should_continue_prior:
            prior_c = previous_state.prior_constraints or ProductConstraints(
                brand=previous_state.prior_brand,
                product_line=previous_state.prior_product_line,
                category=previous_state.prior_category,
                sub_category=previous_state.prior_sub_category,
            )

            # 8. Contextual refinement / pagination ("lavender wali", "TPE wali 600 ke andar", "more", "in stock?")
            # Require genuine refinement/pagination/clarification evidence — NEVER blindly swallow unrelated queries!
            if (
                not has_curr_head_noun
                and not has_explicit_entity
                and not refs
                and not has_policy_topic
                and category_gate.status != "unsupported_type"
                and (
                    previous_state.awaiting_clarification
                    or current_constraints.has_hard_constraints
                    or has_refinement_signals
                    or is_pagination_more
                )
            ):
                refs.append(
                    ContextReference(
                        reference_type="variant_refinement",
                        matched_span=("pagination_more" if is_pagination_more else normalized_query),
                        resolved_product_ids=candidates,
                        is_unresolved=False,
                    )
                )
                if (
                    len(active_ids) == 1
                    and merged.exact_product_id is None
                    and not is_pagination_more
                    and not _SHOW_OR_SWAP_RE.search(normalized_query)
                ):
                    merged.exact_product_id = active_ids[0]

            # Inherit taxonomy & brand/line if current turn didn't specify a new category/entity
            if not has_curr_head_noun:
                if merged.sub_category is None and prior_c.sub_category:
                    merged.sub_category = prior_c.sub_category
                    updates.inherited_fields.append("sub_category")
                if merged.category is None and prior_c.category:
                    merged.category = prior_c.category
                    updates.inherited_fields.append("category")
                if not has_explicit_entity:
                    if merged.brand is None and prior_c.brand:
                        merged.brand = prior_c.brand
                        updates.inherited_fields.append("brand")
                    if merged.product_line is None and prior_c.product_line:
                        merged.product_line = prior_c.product_line
                        updates.inherited_fields.append("product_line")
            else:
                if prior_c.sub_category and merged.sub_category and merged.sub_category != prior_c.sub_category:
                    updates.replaced_fields.append("sub_category")

            # Budget inheritance vs replacement
            if merged.max_price_inr is not None:
                if prior_c.max_price_inr is not None and prior_c.max_price_inr != merged.max_price_inr:
                    updates.replaced_fields.append("max_price_inr")
                elif prior_c.max_price_inr is None:
                    updates.added_fields.append("max_price_inr")
            elif prior_c.max_price_inr is not None and not bam:
                merged.max_price_inr = prior_c.max_price_inr
                merged.max_price_inclusive = prior_c.max_price_inclusive
                updates.inherited_fields.append("max_price_inr")

            if merged.min_price_inr is not None:
                if prior_c.min_price_inr is not None and prior_c.min_price_inr != merged.min_price_inr:
                    updates.replaced_fields.append("min_price_inr")
                elif prior_c.min_price_inr is None:
                    updates.added_fields.append("min_price_inr")
            elif prior_c.min_price_inr is not None:
                merged.min_price_inr = prior_c.min_price_inr
                merged.min_price_inclusive = prior_c.min_price_inclusive
                updates.inherited_fields.append("min_price_inr")

            # Structured attribute inheritance vs replacement
            curr_attr_by_key = {ac.key: ac for ac in merged.attribute_constraints}
            prior_attr_by_key = {ac.key: ac for ac in prior_c.attribute_constraints}

            for ak, curr_ac in curr_attr_by_key.items():
                if ak in prior_attr_by_key:
                    if prior_attr_by_key[ak].value != curr_ac.value:
                        updates.replaced_fields.append(f"attr:{ak}")
                else:
                    updates.added_fields.append(f"attr:{ak}")

            for ak, prior_ac in prior_attr_by_key.items():
                if ak not in curr_attr_by_key:
                    # Check if user explicitly said "instead of <prior_val>" or "remove <ak>"
                    if f"instead of {str(prior_ac.value).lower()}" in normalized_query or f"no {ak}" in normalized_query:
                        updates.removed_fields.append(f"attr:{ak}")
                    else:
                        merged.attribute_constraints.append(prior_ac.model_copy(deep=True))
                        updates.inherited_fields.append(f"attr:{ak}")

            same_cat_thread = (
                not has_curr_head_noun
                or not previous_state.prior_sub_category
                or previous_state.prior_sub_category in category_gate.matched_sub_categories
            )
            if previous_state.awaiting_clarification and previous_state.prior_requested_facts and same_cat_thread:
                inherited_facts = list(previous_state.prior_requested_facts)

        return ContextParseOutcome(
            references=refs,
            merged_constraints=merged,
            updates=updates,
            inherited_requested_facts=inherited_facts,
        )
