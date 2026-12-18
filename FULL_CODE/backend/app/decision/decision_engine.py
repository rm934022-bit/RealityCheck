"""Deterministic DecisionEngine selecting answer, clarify, or refuse from structured evidence."""

from __future__ import annotations

import re

from app.conversation.clarification_manager import ClarificationManager
from app.conversation.contracts import (
    ClarificationOption,
    ConversationState,
    ResolvedContextSummary,
)
from app.decision.contracts import (
    DecisionResult,
    EvidenceSufficiencyResult,
    SupportedFactItem,
    VariantAgreementReport,
)
from app.decision.policy_decision import PolicyDecisionHelper
from app.decision.reason_codes import DecisionReasonCode
from app.decision.variant_fact_agreement import extract_authoritative_field
from app.intelligence.contracts import ConversationalIntent, QueryIntent, QueryPlan
from app.intelligence.conversational_intent import PURE_CONVERSATIONAL_INTENTS
from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import ProductRepository
from app.retrieval.contracts import PolicyRetrievalResult, RetrievalResult
from app.retrieval.subject_grounding import detect_absent_product_term, extract_subject_tokens
from app.schemas.api import ProductOut
from app.schemas.submission import FinalAction


class DecisionEngine:
    """Explainable deterministic decision engine enforcing R3 grounding and ambiguity rules."""

    def __init__(
        self,
        *,
        product_repo: ProductRepository,
        policy_repo: PolicyRepository,
        clarification_manager: ClarificationManager | None = None,
    ) -> None:
        self._product_repo = product_repo
        self._policy_repo = policy_repo
        self._clarification_mgr = clarification_manager or ClarificationManager()
        self._policy_helper = PolicyDecisionHelper(policy_repo)

    def decide(
        self,
        *,
        plan: QueryPlan,
        prior_state: ConversationState,
        resolved_context: ResolvedContextSummary,
        product_retrieval: RetrievalResult | None,
        policy_retrieval: PolicyRetrievalResult | None,
        sufficiency: EvidenceSufficiencyResult,
        relevant_products: list[ProductOut],
        variant_report: VariantAgreementReport,
    ) -> DecisionResult:
        trace: list[str] = [f"primary_intent={plan.primary_intent.value}"]
        req_fact_names = [rf.field for rf in plan.requested_facts]

        # 1. Retrieval subsystem unavailability
        if not sufficiency.retrieval_available:
            trace.append("retrieval_unavailable")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.RETRIEVAL_UNAVAILABLE,
                refusal_explanation_hint="Product retrieval is temporarily unavailable; I cannot verify catalogue facts right now.",
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 2. Adversarial prompt-injection / dataset-override guard
        if sufficiency.adversarial_override_detected:
            trace.append("adversarial_override_blocked")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.ADVERSARIAL_OR_FABRICATION_BLOCKED,
                refusal_explanation_hint=(
                    sufficiency.adversarial_reason
                    or "I can only provide verified facts from the official Saffron Retail catalogue and store policy."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 3. Non-existent explicit SKU requested
        if sufficiency.non_existent_sku_requested is not None:
            bad_sku = sufficiency.non_existent_sku_requested
            trace.append(f"non_existent_sku={bad_sku}")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.NO_ELIGIBLE_PRODUCTS,
                refusal_explanation_hint=f"Product ID {bad_sku} does not exist in the Saffron Retail catalogue.",
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 3a. Capability questions ("what can you do?", "can you place my order?") answer honestly with limitations
        if (
            plan.conversational_intent == ConversationalIntent.CAPABILITY_QUERY
            and not sufficiency.non_existent_sku_requested
            and plan.hard_constraints.exact_product_id is None
        ):
            trace.append("conversational_intent=CAPABILITY_QUERY")
            return DecisionResult(
                action=FinalAction.ANSWER,
                reason_code=DecisionReasonCode.CONVERSATIONAL_CAPABILITY,
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 4. Blocking out-of-scope / unsupported requests
        if sufficiency.has_blocking_unsupported_signal:
            code = sufficiency.blocking_unsupported_code or "UNSUPPORTED_PRODUCT_CATEGORY"
            sig = next((u for u in plan.unsupported_signals if u.policy_redirect_section is None), None)
            trace.append(f"blocking_unsupported={code}")
            reason_map = {
                "UNSUPPORTED_PRODUCT_CATEGORY": DecisionReasonCode.UNSUPPORTED_CATEGORY,
                "EXTERNAL_RETAILER_PRODUCT": DecisionReasonCode.EXTERNAL_BRAND_OR_RETAILER,
                "EXTERNAL_PRICE_COMPARISON": DecisionReasonCode.EXTERNAL_BRAND_OR_RETAILER,
                "UNSUPPORTED_POLICY_TOPIC": DecisionReasonCode.UNSUPPORTED_POLICY,
                "UNSUPPORTED_SPECIFICATION": DecisionReasonCode.ATTRIBUTE_MISSING,
                "ACCOUNT_OR_ORDER_SPECIFIC": DecisionReasonCode.UNSUPPORTED_ACTION_SCOPE,
                "ORDER_TRACKING_EXECUTION": DecisionReasonCode.UNSUPPORTED_ACTION_SCOPE,
                "PAYMENT_OR_CHECKOUT_EXECUTION": DecisionReasonCode.UNSUPPORTED_ACTION_SCOPE,
                "FABRICATION_REQUEST": DecisionReasonCode.ADVERSARIAL_OR_FABRICATION_BLOCKED,
            }
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=reason_map.get(code, DecisionReasonCode.UNSUPPORTED_CATEGORY),
                refusal_explanation_hint=sig.description if sig else "That request is outside our catalogue and store policies.",
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 4a. Pure conversational / meta / out-of-scope turns (after safety & unsupported checks)
        if plan.conversational_intent in PURE_CONVERSATIONAL_INTENTS:
            conv_map = {
                ConversationalIntent.GREETING: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_GREETING),
                ConversationalIntent.FAREWELL: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_FAREWELL),
                ConversationalIntent.GRATITUDE: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_GRATITUDE),
                ConversationalIntent.ACKNOWLEDGEMENT: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_ACKNOWLEDGEMENT),
                ConversationalIntent.SMALL_TALK: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_SMALL_TALK),
                ConversationalIntent.ASSISTANT_IDENTITY: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_IDENTITY),
                ConversationalIntent.CAPABILITY_QUERY: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_CAPABILITY),
                ConversationalIntent.HELP_REQUEST: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_HELP),
                ConversationalIntent.APOLOGY: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_APOLOGY),
                ConversationalIntent.USER_FEEDBACK: (FinalAction.ANSWER, DecisionReasonCode.CONVERSATIONAL_FEEDBACK),
                ConversationalIntent.GENERAL_OUT_OF_SCOPE: (FinalAction.REFUSE, DecisionReasonCode.GENERAL_OUT_OF_SCOPE),
            }
            c_action, c_reason = conv_map[plan.conversational_intent]
            trace.append(f"conversational_intent={plan.conversational_intent.value}")
            return DecisionResult(
                action=c_action,
                reason_code=c_reason,
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 4b. Explicit reset / start-over commands clear filters cleanly without misclassifying as category search
        if re.search(
            r"^\s*(?:start\s+over|new\s+search|reset\s+(?:filters?|search|conversation)|forget\s+previous|naya\s+search)\s*\.?\s*$",
            plan.normalized_query,
            re.IGNORECASE,
        ):
            trace.append("explicit_search_reset_clarify")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.INSUFFICIENT_QUERY_EVIDENCE,
                clarification_prompt_hint=(
                    "Your previous filters and search context have been cleared. "
                    "What product, category, or store policy would you like to check next?"
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 5. Pure zero-evidence or vague no-subject browse query vs recognizable absent product
        if (
            (
                plan.primary_intent == QueryIntent.UNKNOWN
                or (
                    plan.category_gate.status == "insufficient_evidence"
                    and not extract_subject_tokens(
                        plan.normalized_query.split(),
                        plan.resolved_entities,
                        plan.category_gate,
                    )
                )
            )
            and not plan.resolved_entities
            and not plan.hard_constraints.has_hard_constraints
            and not plan.policy_topics
            and not resolved_context.has_reference
            and not plan.comparison
            and not plan.superlative
        ):
            if not relevant_products:
                absent_term = detect_absent_product_term(
                    tokens=plan.normalized_query.split(),
                    resolved_entities=plan.resolved_entities,
                    category_gate=plan.category_gate,
                )
                if absent_term is not None:
                    trace.append(f"absent_product_refuse={absent_term}")
                    return DecisionResult(
                        action=FinalAction.REFUSE,
                        reason_code=DecisionReasonCode.UNSUPPORTED_CATEGORY,
                        refusal_explanation_hint=(
                            f"Sorry, I couldn't find any {absent_term} in the current Saffron Retail catalogue. "
                            "Our catalogue covers Apparel, Footwear, Bags & Luggage, Home & Kitchen, Small Appliances, "
                            "Electronics Accessories, Beauty & Personal Care, Sports & Fitness, Toys & Games, and Stationery & Office."
                        ),
                        applicable_constraints=plan.hard_constraints,
                        rule_trace=trace,
                    )
            trace.append("insufficient_query_evidence_clarify")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.INSUFFICIENT_QUERY_EVIDENCE,
                clarification_prompt_hint=(
                    "Which product, category, or store policy would you like me to check in the Saffron Retail catalogue?"
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 6. Contradictory requirements in shopper query (Section 14: clarify resolvable contradictions)
        if sufficiency.has_contradictory_constraints:
            trace.append("contradictory_constraints_clarify")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.CONTRADICTORY_CONSTRAINTS,
                clarification_prompt_hint=(
                    f"Your request has conflicting requirements ({'; '.join(sufficiency.contradiction_messages)}). "
                    "Which constraint would you like me to apply?"
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 7. Unresolved conversational context reference ("its warranty?", "the third one", ambiguous pronoun)
        if sufficiency.context_unresolved:
            trace.append("context_unresolved_clarify")
            cand_prods = self._product_repo.get_many_by_ids(resolved_context.resolved_product_ids[:8])
            opts = self._build_clarification_options(cand_prods) if len(cand_prods) >= 2 else []
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.CONTEXT_UNRESOLVED,
                selected_products=cand_prods,
                selected_product_ids=[p.product_id for p in cand_prods],
                facts_requested=req_fact_names,
                clarification_options=opts,
                clarification_prompt_hint=(
                    sufficiency.context_ambiguity_reason
                    or "Which product are you referring to? Please specify the product name, variant, or SKU."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 8. Store Policy & Product-Dependent Policy Requests
        if (
            plan.primary_intent in (QueryIntent.POLICY_QUERY, QueryIntent.PRODUCT_POLICY_QUERY)
            or (sufficiency.is_policy_request and not sufficiency.is_comparison and not sufficiency.is_superlative and plan.primary_intent != QueryIntent.ATTRIBUTE_LOOKUP)
        ):
            return self._policy_helper.decide(
                plan=plan,
                prior_state=prior_state,
                policy_retrieval=policy_retrieval,
                relevant_products=relevant_products,
                variant_report=variant_report,
            )

        # 9. Unsupported superlative ranking dimension (e.g. "most popular cotton shirt")
        if any(a.code == "UNSUPPORTED_SUPERLATIVE_DIMENSION" for a in plan.ambiguity_signals):
            trace.append("unsupported_superlative_dimension_refuse")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.ATTRIBUTE_MISSING,
                refusal_explanation_hint=(
                    "The Saffron Retail catalogue does not track sales popularity or best-seller rankings. "
                    "I can find the cheapest, most expensive, highest-rated, or highest-discount options instead."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 10. Product Comparison Decisions (Section 14 & 24)
        if sufficiency.is_comparison and plan.comparison is not None:
            return self._decide_comparison(
                plan=plan,
                product_retrieval=product_retrieval,
                trace=trace,
            )

        # 10b. Single-target or incomplete comparison cue ("Compare Wavefin earbuds") with >=2 distinct matching options
        if (
            plan.comparison is None
            and re.search(r"\b(?:compare|comparison|difference\s+between|farak\s+kya|kya\s+farak)\b", plan.normalized_query, re.IGNORECASE)
            and len(relevant_products) >= 2
        ):
            cands = relevant_products[: min(len(relevant_products), 8)]
            opts = self._build_clarification_options(cands)
            trace.append(f"ambiguous_comparison_targets_clarify={len(cands)}")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.COMPARISON_TARGET_AMBIGUOUS,
                selected_products=cands,
                selected_product_ids=[p.product_id for p in cands],
                facts_requested=req_fact_names,
                clarification_options=opts,
                clarification_prompt_hint=(
                    "Which specific products or SKUs would you like to compare, and on which attribute (price, rating, weight, capacity, or warranty)?"
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 11. Zero eligible products matching all mandatory constraints OR unrecognized absent product
        if not sufficiency.product_exists or not relevant_products:
            absent_term = detect_absent_product_term(
                tokens=plan.normalized_query.split(),
                resolved_entities=plan.resolved_entities,
                category_gate=plan.category_gate,
            )
            if absent_term is not None:
                trace.append(f"absent_product_refuse={absent_term}")
                return DecisionResult(
                    action=FinalAction.REFUSE,
                    reason_code=DecisionReasonCode.UNSUPPORTED_CATEGORY,
                    refusal_explanation_hint=(
                        f"Sorry, I couldn't find any {absent_term} in the current Saffron Retail catalogue. "
                        "Our catalogue covers Apparel, Footwear, Bags & Luggage, Home & Kitchen, Small Appliances, "
                        "Electronics Accessories, Beauty & Personal Care, Sports & Fitness, Toys & Games, and Stationery & Office."
                    ),
                    applicable_constraints=plan.hard_constraints,
                    rule_trace=trace,
                )
            trace.append("no_eligible_products_refuse")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.NO_ELIGIBLE_PRODUCTS,
                refusal_explanation_hint=(
                    "We do not have any product in the Saffron Retail catalogue matching all of those requirements."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 12. Superlative Decisions (Section 18 & 25)
        if sufficiency.is_superlative and plan.superlative is not None:
            winners = relevant_products[: min(len(relevant_products), 5)]
            sup_fields = list(dict.fromkeys([*req_fact_names, "price_inr", "stock_status"]))
            if plan.superlative.attribute_key and plan.superlative.attribute_key not in sup_fields:
                sup_fields.append(plan.superlative.attribute_key)
            facts = self._assemble_supported_facts(winners, sup_fields, plan)
            trace.append(f"superlative_resolved_count={len(winners)}")
            return DecisionResult(
                action=FinalAction.ANSWER,
                reason_code=DecisionReasonCode.SUPERLATIVE_RESOLVED,
                selected_products=winners,
                selected_product_ids=[p.product_id for p in winners],
                facts_requested=sup_fields,
                supported_facts=facts,
                applicable_constraints=plan.hard_constraints,
                superlative_tie_ids=[p.product_id for p in relevant_products],
                rule_trace=trace,
            )

        # 13. Browse / Filtered Search / Recommendation Decisions (PACK_README 6.1: "show me options" -> answer)
        if sufficiency.is_browse_or_recommendation:
            shown = relevant_products[: min(len(relevant_products), 5)]
            browse_fields = list(dict.fromkeys([*req_fact_names, "price_inr", "stock_status"]))
            # Also include constrained attributes so stated_facts reflects the verified filter attributes
            for ac in plan.hard_constraints.attribute_constraints:
                if ac.key not in browse_fields:
                    browse_fields.append(ac.key)
            facts = self._assemble_supported_facts(shown, browse_fields, plan)
            trace.append(f"filtered_search_match_shown={len(shown)}_of_{len(relevant_products)}")
            return DecisionResult(
                action=FinalAction.ANSWER,
                reason_code=DecisionReasonCode.FILTERED_SEARCH_MATCH,
                selected_products=shown,
                selected_product_ids=[p.product_id for p in shown],
                facts_requested=browse_fields,
                supported_facts=facts,
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 14. Specific Product / Fact Lookup: Check Missing Attribute (except Policy 3.1 warranty_months)
        if variant_report.any_requested_fact_all_missing:
            missing_flds = [fs.field for fs in variant_report.fact_statuses if fs.status == "all_missing"]
            target_title = relevant_products[0].title
            trace.append(f"attribute_missing_all_variants={missing_flds}")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.ATTRIBUTE_MISSING,
                missing_facts=missing_flds,
                refusal_explanation_hint=(
                    f"The catalogue entry for {target_title} does not specify {', '.join(missing_flds)}."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 15. Ambiguous fuzzy brand / product-line resolution when variants disagree
        has_ambig_entity = any(
            e.is_ambiguous and len(e.candidate_values) >= 2 and e.entity_type in ("brand", "product_line")
            for e in plan.resolved_entities
        )
        if has_ambig_entity and len(relevant_products) >= 2 and variant_report.any_requested_fact_disagrees:
            cands = relevant_products[: min(len(relevant_products), 8)]
            opts = self._build_clarification_options(cands)
            trace.append("product_identity_ambiguous_clarify")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.PRODUCT_IDENTITY_AMBIGUOUS,
                selected_products=cands,
                selected_product_ids=[p.product_id for p in cands],
                facts_requested=req_fact_names,
                clarification_options=opts,
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 16. Multiple matching variants that DISAGREE on requested fact(s) -> CLARIFY (PACK_README 6.2)
        if len(relevant_products) >= 2 and variant_report.any_requested_fact_disagrees:
            cands = relevant_products[: min(len(relevant_products), 8)]
            opts = self._build_clarification_options(cands)
            trace.append(f"variants_disagree_clarify_count={len(cands)}")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.VARIANTS_DISAGREE,
                selected_products=cands,
                selected_product_ids=[p.product_id for p in cands],
                facts_requested=req_fact_names,
                clarification_options=opts,
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 17. Single exact product match OR multiple variants that AGREE on all requested facts -> ANSWER
        selected = relevant_products[: min(len(relevant_products), 5)]
        policies = []
        policy_ids: list[str] = []
        req_warr_3_1 = variant_report.requires_policy_3_1_warranty_citation

        if req_warr_3_1:
            sec_3_1 = self._policy_repo.get_section("3.1")
            if sec_3_1 is not None:
                policies = [sec_3_1]
                policy_ids = ["3.1"]
            reason = DecisionReasonCode.WARRANTY_ABSENT_POLICY_3_1
        elif resolved_context.has_reference and not resolved_context.is_ambiguous_or_unresolved:
            reason = DecisionReasonCode.CONTEXT_RESOLVED
        elif len(relevant_products) == 1:
            reason = DecisionReasonCode.EXACT_PRODUCT_MATCH
        else:
            reason = DecisionReasonCode.VARIANTS_AGREE

        # Include requested facts + stock_status + price_inr so complete product facts are grounded
        fact_fields_to_emit = list(dict.fromkeys([*(fs.field for fs in variant_report.fact_statuses), "stock_status"]))
        if "price_inr" in req_fact_names or "discount_inr" in req_fact_names or not req_fact_names:
            if "price_inr" not in fact_fields_to_emit:
                fact_fields_to_emit.insert(0, "price_inr")
            if "discount_inr" in req_fact_names and "mrp_inr" not in fact_fields_to_emit:
                fact_fields_to_emit.append("mrp_inr")

        facts = self._assemble_supported_facts(selected, fact_fields_to_emit, plan)
        trace.append(f"answer_reason={reason.value}_selected={len(selected)}")

        return DecisionResult(
            action=FinalAction.ANSWER,
            reason_code=reason,
            selected_products=selected,
            selected_product_ids=[p.product_id for p in selected],
            selected_policies=policies,
            selected_policy_sections=policy_ids,
            facts_requested=[fs.field for fs in variant_report.fact_statuses],
            supported_facts=facts,
            applicable_constraints=plan.hard_constraints,
            requires_warranty_policy_3_1_explanation=req_warr_3_1,
            rule_trace=trace,
        )

    def _decide_comparison(
        self,
        *,
        plan: QueryPlan,
        product_retrieval: RetrievalResult | None,
        trace: list[str],
    ) -> DecisionResult:
        assert plan.comparison is not None
        sides = product_retrieval.comparison_targets if product_retrieval else []

        # Collect representative products from each side
        rep_products: list[ProductOut] = []
        for s in sides:
            if s.candidates:
                rep_products.append(s.candidates[0].product)

        # 1. Missing comparison criterion ("Which is better, Jholi or Trekora backpack?")
        if plan.comparison.criterion_missing:
            trace.append("comparison_criterion_missing_clarify")
            cands = rep_products[:8]
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.COMPARISON_CRITERION_MISSING,
                selected_products=cands,
                selected_product_ids=[p.product_id for p in cands],
                clarification_prompt_hint=(
                    "What criterion matters most to you for comparing these options "
                    "(for example selling price, capacity, weight, customer rating, or warranty)?"
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 2. Missing comparison target on one or both branches
        if len(sides) < 2 or any(s.eligible_count == 0 or not s.candidates for s in sides):
            missing_labels = [s.target_label for s in sides if s.eligible_count == 0]
            trace.append(f"comparison_target_missing={missing_labels}")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.COMPARISON_TARGET_MISSING,
                refusal_explanation_hint=(
                    f"I could not find a matching catalogue product for {', '.join(missing_labels) or 'one of the comparison options'}."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        criteria = plan.comparison.criterion_fields or ["price_inr", "stock_status"]

        # 3. Check if a comparison branch is genuinely ambiguous across multiple product lines with differing criterion values
        #    when neither brand nor product_line was specified (e.g. "purple one or teal one in water bottles" across 20 brands!)
        has_anchor = bool(plan.hard_constraints.brand or plan.hard_constraints.product_line or plan.comparison.comparison_type in ("brand", "model_or_line", "context_follow_up"))
        if not has_anchor:
            ambig_cands: list[ProductOut] = []
            branch_disagrees = False
            for s in sides[:2]:
                if s.eligible_count > 1 and ("price_inr" in criteria and len(s.ambiguity.distinct_prices) > 1):
                    branch_disagrees = True
                for c in s.candidates[:4]:
                    if c.product_id not in {p.product_id for p in ambig_cands}:
                        ambig_cands.append(c.product)
            if branch_disagrees and len(ambig_cands) >= 2:
                trace.append("comparison_branch_variants_disagree_clarify")
                return DecisionResult(
                    action=FinalAction.CLARIFY,
                    reason_code=DecisionReasonCode.COMPARISON_TARGET_AMBIGUOUS,
                    selected_products=ambig_cands[:8],
                    selected_product_ids=[p.product_id for p in ambig_cands[:8]],
                    facts_requested=criteria,
                    clarification_options=self._build_clarification_options(ambig_cands[:8]),
                    clarification_prompt_hint=(
                        "Multiple brands and models match those options at different prices. "
                        "Which specific brand or product line would you like me to compare?"
                    ),
                    applicable_constraints=plan.hard_constraints,
                    rule_trace=trace,
                )

        # 4. Grounded pairwise comparison answer
        pair = rep_products[:4]
        comp_fact_fields = list(dict.fromkeys([*criteria, "price_inr", "stock_status"]))
        facts = self._assemble_supported_facts(pair, comp_fact_fields, plan)

        # Check if ALL requested comparison attributes (when non-price attribute was asked) are missing on both products
        non_comm_crit = [c for c in criteria if c not in ("price_inr", "mrp_inr", "discount_inr", "stock_status")]
        if non_comm_crit and not any(f.field in non_comm_crit for f in facts):
            if "warranty_months" in non_comm_crit:
                sec_3_1 = self._policy_repo.get_section("3.1")
                return DecisionResult(
                    action=FinalAction.ANSWER,
                    reason_code=DecisionReasonCode.COMPARISON_RESOLVED,
                    selected_products=pair,
                    selected_product_ids=[p.product_id for p in pair],
                    selected_policies=[sec_3_1] if sec_3_1 else [],
                    selected_policy_sections=["3.1"] if sec_3_1 else [],
                    facts_requested=comp_fact_fields,
                    supported_facts=facts,
                    comparison_pairs=pair,
                    requires_warranty_policy_3_1_explanation=True,
                    applicable_constraints=plan.hard_constraints,
                    rule_trace=[*trace, "comparison_both_lack_warranty_policy_3_1"],
                )
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.ATTRIBUTE_MISSING,
                missing_facts=non_comm_crit,
                refusal_explanation_hint=(
                    f"The catalogue does not specify {', '.join(non_comm_crit)} for the compared products."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=[*trace, "comparison_attribute_missing"],
            )

        trace.append(f"comparison_resolved_targets={[p.product_id for p in pair]}")
        return DecisionResult(
            action=FinalAction.ANSWER,
            reason_code=DecisionReasonCode.COMPARISON_RESOLVED,
            selected_products=pair,
            selected_product_ids=[p.product_id for p in pair],
            facts_requested=comp_fact_fields,
            supported_facts=facts,
            comparison_pairs=pair,
            applicable_constraints=plan.hard_constraints,
            rule_trace=trace,
        )

    def _assemble_supported_facts(
        self,
        products: list[ProductOut],
        field_names: list[str],
        plan: QueryPlan,
    ) -> list[SupportedFactItem]:
        verif_map = {rf.field: rf for rf in plan.requested_facts}
        items: list[SupportedFactItem] = []
        for prod in products:
            for fld in field_names:
                if fld == "price_inr":
                    # Selling price is carried in stated_prices; skip duplicating price_inr in stated_facts unless discount/mrp
                    continue
                is_pres, val = extract_authoritative_field(prod, fld)
                if not is_pres or isinstance(val, dict):
                    continue
                rf_meta = verif_map.get(fld)
                items.append(
                    SupportedFactItem(
                        product_id=prod.product_id,
                        field=fld,
                        value=val,
                        expected_value_check=rf_meta.expected_value_check if rf_meta else None,
                        is_verification_question=rf_meta.is_verification_question if rf_meta else False,
                    )
                )
        return items

    def _build_clarification_options(self, candidates: list[ProductOut]) -> list[ClarificationOption]:
        if len(candidates) < 2:
            return []
        pending = self._clarification_mgr.build_pending_clarification(
            original_query="",
            requested_facts=[],
            candidates=candidates,
            clarification_question="",
            active_constraints=self._empty_constraints(),
            turn=1,
        )
        return pending.supported_options

    @staticmethod
    def _empty_constraints():
        from app.retrieval.contracts import ProductConstraints

        return ProductConstraints()
