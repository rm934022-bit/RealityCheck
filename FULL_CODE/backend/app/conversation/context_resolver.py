"""ContextResolver resolving anaphora, ordinals, and relative price references against authoritative IDs."""

from __future__ import annotations

import re

from app.conversation.clarification_manager import ClarificationManager
from app.conversation.contracts import (
    ConversationState,
    ResolvedContextSummary,
    TopicTransitionType,
)
from app.intelligence.contracts import QueryPlan
from app.repositories.product_repository import ProductRepository


class ContextResolver:
    """Resolves conversational references against previously displayed authoritative product IDs."""

    def __init__(
        self,
        product_repo: ProductRepository,
        clarification_manager: ClarificationManager | None = None,
    ) -> None:
        self._product_repo = product_repo
        self._clarification_mgr = clarification_manager or ClarificationManager()

    def resolve(
        self,
        *,
        plan: QueryPlan,
        prior_state: ConversationState,
        transition: TopicTransitionType,
    ) -> ResolvedContextSummary:
        # 1. Pending clarification short reply resolution
        if (
            prior_state.pending_clarification is not None
            and transition == TopicTransitionType.CANDIDATE_SELECTION
        ):
            cand_prods = self._product_repo.get_many_by_ids(
                prior_state.pending_clarification.candidate_product_ids
            )
            matched_ids = self._clarification_mgr.resolve_reply(
                pending=prior_state.pending_clarification,
                plan=plan,
                candidate_products=cand_prods,
            )
            if matched_ids:
                return ResolvedContextSummary(
                    has_reference=True,
                    reference_type="pending_clarification_reply",
                    matched_span=plan.original_query,
                    resolved_product_ids=matched_ids,
                    is_ambiguous_or_unresolved=False,
                    resolved_from_clarification=True,
                )
            # Customer gave an unresolvable reply while clarification is still open
            if not plan.context_references:
                return ResolvedContextSummary(
                    has_reference=True,
                    reference_type="pending_clarification_reply",
                    matched_span=plan.original_query,
                    resolved_product_ids=list(prior_state.pending_clarification.candidate_product_ids),
                    is_ambiguous_or_unresolved=True,
                    ambiguity_reason="Reply did not uniquely match one of the pending clarification options.",
                    resolved_from_clarification=False,
                )

        if not plan.context_references:
            return ResolvedContextSummary(has_reference=False)

        displayed = list(prior_state.displayed_product_ids)
        active = list(prior_state.active_product_ids)
        primary_ref = plan.context_references[0]
        q_low = plan.normalized_query.lower()

        # 2. Ordinal selection ("the first one", "the second one", "the last one") in exact display order
        for ref in plan.context_references:
            if ref.reference_type == "ordinal_selection" and ref.ordinal_index is not None:
                if not displayed:
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="ordinal_selection",
                        matched_span=ref.matched_span,
                        resolved_product_ids=[],
                        is_ambiguous_or_unresolved=True,
                        ambiguity_reason="No previously displayed products exist for ordinal reference.",
                    )
                idx = ref.ordinal_index
                if idx == -1:
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="ordinal_selection",
                        matched_span=ref.matched_span,
                        resolved_product_ids=[displayed[-1]],
                        is_ambiguous_or_unresolved=False,
                    )
                if 0 <= idx < len(displayed):
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="ordinal_selection",
                        matched_span=ref.matched_span,
                        resolved_product_ids=[displayed[idx]],
                        is_ambiguous_or_unresolved=False,
                    )
                return ResolvedContextSummary(
                    has_reference=True,
                    reference_type="ordinal_selection",
                    matched_span=ref.matched_span,
                    resolved_product_ids=displayed,
                    is_ambiguous_or_unresolved=True,
                    ambiguity_reason=(
                        f"Requested option #{idx + 1}, but only {len(displayed)} product(s) were displayed."
                    ),
                )

        # 3. Relative price selection ("the cheaper one", "the costlier one", "sasta wala")
        for ref in plan.context_references:
            if ref.reference_type == "relative_price_shift":
                if re.search(
                    r"\b(?:the\s+cheaper\s+one|sast[aei]\s+wal[aei]|the\s+costlier\s+one|meh(?:e)?ng[aei]\s+wal[aei])\b",
                    q_low,
                ):
                    pool_ids = displayed or active
                    if not pool_ids:
                        return ResolvedContextSummary(
                            has_reference=True,
                            reference_type="relative_price_shift",
                            matched_span=ref.matched_span,
                            resolved_product_ids=[],
                            is_ambiguous_or_unresolved=True,
                            ambiguity_reason="No prior products available to compare prices.",
                        )
                    prods = self._product_repo.get_many_by_ids(pool_ids)
                    if not prods:
                        return ResolvedContextSummary(
                            has_reference=True,
                            reference_type="relative_price_shift",
                            matched_span=ref.matched_span,
                            resolved_product_ids=[],
                            is_ambiguous_or_unresolved=True,
                            ambiguity_reason="Prior product IDs could not be loaded.",
                        )
                    want_costlier = bool(re.search(r"\b(?:costlier|meh(?:e)?ng[aei])\b", q_low))
                    target_price = (
                        max(p.price_inr for p in prods)
                        if want_costlier
                        else min(p.price_inr for p in prods)
                    )
                    winners = [p.product_id for p in prods if p.price_inr == target_price]
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="relative_price_shift",
                        matched_span=ref.matched_span,
                        resolved_product_ids=winners,
                        is_ambiguous_or_unresolved=(len(winners) != 1),
                        ambiguity_reason=(
                            "Multiple displayed products share the same price." if len(winners) > 1 else None
                        ),
                    )

        # 4. Dual / plural pronouns ("both of them", "dono")
        for ref in plan.context_references:
            if ref.reference_type == "pronoun_dual_or_plural":
                pool_ids = prior_state.previous_comparison_targets or displayed or active
                if len(pool_ids) == 2:
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="pronoun_dual_or_plural",
                        matched_span=ref.matched_span,
                        resolved_product_ids=list(pool_ids),
                        is_ambiguous_or_unresolved=False,
                    )
                return ResolvedContextSummary(
                    has_reference=True,
                    reference_type="pronoun_dual_or_plural",
                    matched_span=ref.matched_span,
                    resolved_product_ids=list(pool_ids[:10]),
                    is_ambiguous_or_unresolved=True,
                    ambiguity_reason=(
                        "Dual reference ('both') requires 2 prior candidates, "
                        f"but {len(pool_ids)} candidate(s) are in context."
                    ),
                )

        # 5. Singular pronouns ("this one", "that one", "iska", "uska", "wahi", "its ...")
        for ref in plan.context_references:
            if ref.reference_type == "pronoun_singular":
                # Do NOT arbitrarily pick one product if >= 2 products were displayed and no single active SKU exists
                if len(active) == 1:
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="pronoun_singular",
                        matched_span=ref.matched_span,
                        resolved_product_ids=list(active),
                        is_ambiguous_or_unresolved=False,
                    )
                if len(displayed) == 1:
                    return ResolvedContextSummary(
                        has_reference=True,
                        reference_type="pronoun_singular",
                        matched_span=ref.matched_span,
                        resolved_product_ids=list(displayed),
                        is_ambiguous_or_unresolved=False,
                    )
                return ResolvedContextSummary(
                    has_reference=True,
                    reference_type="pronoun_singular",
                    matched_span=ref.matched_span,
                    resolved_product_ids=list(displayed[:10]),
                    is_ambiguous_or_unresolved=True,
                    ambiguity_reason=(
                        "No previous product exists in this conversation."
                        if not displayed
                        else f"Singular reference is ambiguous across {len(displayed)} previously displayed products."
                    ),
                )

        # 6. Same brand / constraint replacement / budget adjustment
        if primary_ref.reference_type == "same_brand_or_type":
            has_brand = bool(prior_state.active_brand or prior_state.active_hard_constraints.brand)
            return ResolvedContextSummary(
                has_reference=True,
                reference_type=primary_ref.reference_type,
                matched_span=primary_ref.matched_span,
                resolved_product_ids=[],
                is_ambiguous_or_unresolved=not has_brand,
                ambiguity_reason=None if has_brand else "No prior brand exists in this conversation.",
            )

        return ResolvedContextSummary(
            has_reference=True,
            reference_type=primary_ref.reference_type,
            matched_span=primary_ref.matched_span,
            resolved_product_ids=list(primary_ref.resolved_product_ids),
            is_ambiguous_or_unresolved=(prior_state.current_turn == 0 and primary_ref.is_unresolved),
            ambiguity_reason="No prior conversation turn exists." if prior_state.current_turn == 0 else None,
        )
