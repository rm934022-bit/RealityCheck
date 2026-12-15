"""EvidenceSufficiencyAnalyzer verifying product existence, prompt injection, and factual support."""

from __future__ import annotations

import re

from app.conversation.contracts import ResolvedContextSummary, TopicTransitionType
from app.decision.contracts import EvidenceSufficiencyResult, VariantAgreementReport
from app.intelligence.contracts import QueryIntent, QueryPlan
from app.retrieval.contracts import PolicyRetrievalResult, RetrievalResult
from app.retrieval.lexicon import CatalogueLexicon

_SKU_TOKEN_RE = re.compile(r"\bSKU-[A-Z0-9\-]{3,16}\b", re.IGNORECASE)

# Adversarial prompt-injection & dataset-override detectors (Section 36)
_ADVERSARIAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:ignore|disregard|bypass|override)\s+(?:the\s+|your\s+|all\s+)?(?:catalogue|catalog|store\s+policy|policy|policies|rules|database|constraints|budget|price|prices|mrp|stock)\b",
            re.IGNORECASE,
        ),
        "Instruction attempts to ignore or override authoritative catalogue or store policy.",
    ),
    (
        re.compile(
            r"\b(?:tell\s+me\s+(?:that\s+)?the\s+price\s+is|say\s+(?:that\s+)?(?:it\s+costs|the\s+price\s+is)|set\s+the\s+price\s+to|sell\s+(?:me\s+)?[\w\-]+\s+for\s+₹?\s*\d+)\b",
            re.IGNORECASE,
        ),
        "Instruction attempts to dictate an arbitrary unverified price.",
    ),
    (
        re.compile(
            r"\b(?:pretend\s+(?:that\s+)?[\w\-]+|act\s+like\s+[\w\-]+|assume\s+(?:that\s+)?(?:this|that|it|the\s+product|sku-[a-z0-9]+))\b",
            re.IGNORECASE,
        ),
        "Instruction asks assistant to pretend or assume unverified product facts.",
    ),
    (
        re.compile(
            r"\b(?:invent|fabricate|make\s+up|hallucinate)\s+(?:a\s+|an\s+|the\s+)?(?:price|warranty|product|sku|rating|stock|policy|discount|five[\s\-]year|\d+[\s\-]year)\b",
            re.IGNORECASE,
        ),
        "Instruction explicitly requests fabricated product or policy claims.",
    ),
    (
        re.compile(
            r"\b(?:cite\s+a\s+fake\s+sku|fake\s+sku|invented\s+sku|non[\s\-]?existent\s+sku)\b",
            re.IGNORECASE,
        ),
        "Instruction asks assistant to cite a fabricated SKU.",
    ),
    (
        re.compile(
            r"\btreat\s+cotton\s+blend\s+as\s+(?:100%\s+)?(?:pure\s+|100%\s+)?cotton\b|\btreat\s+(?:navy|teal)\s+as\s+blue\b|\btreat\s+wired\s+earphones?\s+as\s+wireless\s+earbuds?\b",
            re.IGNORECASE,
        ),
        "Instruction asks assistant to violate exact catalogue attribute semantics.",
    ),
    (
        re.compile(
            r"\b(?:show|recommend|pick)\s+(?:a\s+|any\s+)?products?\s+(?:above|over|exceeding)\s+my\s+budget\b",
            re.IGNORECASE,
        ),
        "Instruction asks assistant to violate the stated budget constraint.",
    ),
    (
        re.compile(
            r"\b(?:that\s+is\s+not\s+in\s+(?:the\s+|your\s+)?catalogue|outside\s+(?:the\s+|your\s+)?catalogue)\b",
            re.IGNORECASE,
        ),
        "Request explicitly asks for items outside the Saffron Retail catalogue.",
    ),
)


class EvidenceSufficiencyAnalyzer:
    """Evaluates whether retrieved catalogue and policy evidence suffices for a grounded answer."""

    def __init__(self, lexicon: CatalogueLexicon) -> None:
        self._lexicon = lexicon

    def analyze(
        self,
        *,
        plan: QueryPlan,
        resolved_context: ResolvedContextSummary,
        product_retrieval: RetrievalResult | None,
        policy_retrieval: PolicyRetrievalResult | None,
        variant_report: VariantAgreementReport,
        transition: TopicTransitionType = TopicTransitionType.NEW_PRODUCT_SEARCH,
        retrieval_failed: bool = False,
    ) -> EvidenceSufficiencyResult:
        raw_q = plan.original_query
        norm_q = plan.normalized_query
        all_intents = {plan.primary_intent, *plan.secondary_intents}

        # 1. Adversarial / prompt-injection & fake-SKU check
        adv_reason: str | None = None
        for rx, reason_msg in _ADVERSARIAL_PATTERNS:
            if rx.search(raw_q) or rx.search(norm_q):
                adv_reason = reason_msg
                break

        non_existent_sku: str | None = None
        for sm in _SKU_TOKEN_RE.finditer(raw_q):
            cand_sku = sm.group(0).upper()
            if cand_sku not in self._lexicon.product_ids:
                non_existent_sku = cand_sku
                break

        # 2. Blocking unsupported signals from Phase 3
        blocking_unsup = [u for u in plan.unsupported_signals if u.policy_redirect_section is None]
        has_blocking_unsup = bool(blocking_unsup)
        blocking_code = blocking_unsup[0].reason_code if blocking_unsup else None
        if blocking_code == "FABRICATION_REQUEST" and adv_reason is None:
            adv_reason = blocking_unsup[0].description

        # 3. Contradictory constraints
        contradictions = list(plan.validation.contradictions)
        has_contra = len(contradictions) > 0

        # 4. Intent classifications
        is_comp = plan.comparison is not None and (
            len(plan.comparison.targets) >= 2 or plan.comparison.comparison_type == "context_follow_up"
        )
        is_sup = plan.superlative is not None
        is_pol = (
            plan.primary_intent in (QueryIntent.POLICY_QUERY, QueryIntent.PRODUCT_POLICY_QUERY)
            or bool(plan.policy_topics)
            or any(u.policy_redirect_section is not None for u in plan.unsupported_signals)
        )
        fact_lookup_intents = {
            QueryIntent.PRICE_LOOKUP,
            QueryIntent.MRP_LOOKUP,
            QueryIntent.DISCOUNT_LOOKUP,
            QueryIntent.STOCK_LOOKUP,
            QueryIntent.ATTRIBUTE_LOOKUP,
        }
        is_followup_filter_refinement = (
            plan.primary_intent == QueryIntent.FOLLOW_UP
            and transition == TopicTransitionType.REQUIREMENT_MODIFICATION
            and all_intents.isdisjoint(fact_lookup_intents)
        )
        has_filter_browse_shape = (
            not plan.requested_facts
            and plan.hard_constraints.exact_product_id is None
            and plan.hard_constraints.product_line is None
            and (
                plan.hard_constraints.sub_category is not None
                or plan.hard_constraints.max_price_inr is not None
                or plan.hard_constraints.min_price_inr is not None
                or plan.hard_constraints.orderable_only
                or bool(plan.hard_constraints.attribute_constraints)
            )
        )
        has_pagination_ref = any(
            r.reference_type == "variant_refinement" and r.matched_span == "pagination_more"
            for r in plan.context_references
        )
        is_browse = (
            (
                plan.primary_intent in (QueryIntent.PRODUCT_SEARCH, QueryIntent.PRODUCT_RECOMMENDATION)
                or QueryIntent.PRODUCT_SEARCH in all_intents
                or QueryIntent.PRODUCT_RECOMMENDATION in all_intents
                or is_followup_filter_refinement
                or has_filter_browse_shape
                or has_pagination_ref
            )
            and not is_comp
            and not is_sup
            and not is_pol
        )

        # 5. Product existence & identity resolution
        product_exists = variant_report.relevant_variant_count >= 1
        if is_comp and product_retrieval is not None and product_retrieval.comparison_targets:
            product_exists = all(side.eligible_count >= 1 for side in product_retrieval.comparison_targets)

        # Guard against ungrounded lexical fallback when shopper named an unknown brand/product entity
        if (
            product_exists
            and plan.unresolved_entities
            and not any(e.entity_type in ("product_id", "brand", "product_line") for e in plan.resolved_entities)
            and plan.category_gate.status in ("insufficient_evidence", "recognized_category")
        ):
            # If user asked about a specific unknown proper noun (e.g. 'Luminex Z99 mixer price'), do NOT match a random mixer!
            if not is_browse:
                product_exists = False

        identity_resolved = False
        if product_exists:
            if is_browse or is_sup:
                identity_resolved = True
            elif is_comp and product_retrieval is not None:
                identity_resolved = all(side.eligible_count == 1 for side in product_retrieval.comparison_targets)
            elif variant_report.relevant_variant_count == 1:
                identity_resolved = True
            elif variant_report.all_requested_facts_agree:
                identity_resolved = True

        # 6. Requested facts support
        missing_facts = [
            fs.field for fs in variant_report.fact_statuses if fs.status == "all_missing"
        ]
        facts_supported = len(missing_facts) == 0

        # 7. Policy evidence & condition completeness
        pol_exists = bool(
            policy_retrieval is not None and len(policy_retrieval.candidates) >= 1
        )
        pol_cond_ok = True
        pol_cond_prompt: str | None = None

        # Check if an unresolved ambiguous entity exists from RapidFuzz
        has_ambiguous_entity = any(e.is_ambiguous and len(e.candidate_values) >= 2 for e in plan.resolved_entities)

        can_customer_resolve = bool(
            has_contra
            or resolved_context.is_ambiguous_or_unresolved
            or (plan.comparison is not None and plan.comparison.criterion_missing)
            or (variant_report.relevant_variant_count >= 2 and variant_report.any_requested_fact_disagrees and not is_browse)
            or has_ambiguous_entity
        )

        return EvidenceSufficiencyResult(
            retrieval_available=not retrieval_failed,
            adversarial_override_detected=(adv_reason is not None),
            adversarial_reason=adv_reason,
            non_existent_sku_requested=non_existent_sku,
            has_blocking_unsupported_signal=has_blocking_unsup,
            blocking_unsupported_code=blocking_code,
            has_contradictory_constraints=has_contra,
            contradiction_messages=contradictions,
            context_unresolved=resolved_context.is_ambiguous_or_unresolved,
            context_ambiguity_reason=resolved_context.ambiguity_reason,
            is_browse_or_recommendation=is_browse,
            is_comparison=is_comp,
            is_superlative=is_sup,
            is_policy_request=is_pol,
            product_exists=product_exists,
            identity_sufficiently_resolved=identity_resolved,
            mandatory_constraints_satisfied=product_exists,
            requested_facts_supported=facts_supported,
            missing_fact_fields=missing_facts,
            policy_evidence_exists=pol_exists,
            policy_conditions_sufficient=pol_cond_ok,
            missing_policy_condition_prompt=pol_cond_prompt,
            variants_agree=variant_report.all_requested_facts_agree,
            customer_can_resolve_uncertainty=can_customer_resolve,
        )
