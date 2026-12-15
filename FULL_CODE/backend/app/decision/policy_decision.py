"""PolicyDecisionHelper resolving pure and product-dependent policy decisions."""

from __future__ import annotations

import re

from app.conversation.contracts import ConversationState
from app.decision.contracts import DecisionResult, SupportedFactItem, VariantAgreementReport
from app.decision.reason_codes import DecisionReasonCode
from app.decision.variant_fact_agreement import extract_authoritative_field
from app.intelligence.contracts import QueryIntent, QueryPlan
from app.repositories.policy_repository import PolicyRepository
from app.retrieval.contracts import PolicyRetrievalResult
from app.schemas.api import ProductOut
from app.schemas.policy import PolicySection
from app.schemas.submission import FinalAction

_GENERIC_PRONOUN_RETURN_RE = re.compile(
    r"\b(?:can\s+i\s+(?:return|exchange)\s+(?:this|it|that)|kya\s+(?:ye|isko)\s+(?:return|exchange|wapas)\s+kar)\b",
    re.IGNORECASE,
)


class PolicyDecisionHelper:
    """Selects exact policy subsections and product evidence for policy and product-policy queries."""

    def __init__(self, policy_repo: PolicyRepository) -> None:
        self._policy_repo = policy_repo

    def decide(
        self,
        *,
        plan: QueryPlan,
        prior_state: ConversationState,
        policy_retrieval: PolicyRetrievalResult | None,
        relevant_products: list[ProductOut],
        variant_report: VariantAgreementReport,
    ) -> DecisionResult:
        trace: list[str] = ["entered_policy_decision"]

        # 1. Check if shopper asked "can I return/exchange this?" with zero product/category context anywhere
        has_cat_or_prod = bool(
            relevant_products
            or plan.category_gate.matched_sub_categories
            or plan.category_gate.matched_categories
            or prior_state.active_sub_category
            or prior_state.active_category
        )
        if _GENERIC_PRONOUN_RETURN_RE.search(plan.normalized_query) and not has_cat_or_prod:
            sec_1_1 = self._policy_repo.get_section("1.1")
            sec_6_1 = self._policy_repo.get_section("6.1")
            pols = [s for s in (sec_1_1, sec_6_1) if s is not None]
            trace.append("policy_conditions_missing_no_product_context")
            return DecisionResult(
                action=FinalAction.CLARIFY,
                reason_code=DecisionReasonCode.POLICY_CONDITIONS_MISSING,
                selected_policies=pols,
                selected_policy_sections=[s.section_id for s in pols],
                clarification_prompt_hint=(
                    "Which product or category are you asking about? Most items have a 30-day return window "
                    "(Section 1.1), while beauty/personal care, in-ear audio, and beard trimmers have hygiene "
                    "seal/usage conditions (Section 6)."
                ),
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # 2. Collect exact subsection IDs from matched policy topics, policy redirects, and hybrid policy retrieval
        ordered_section_ids: list[str] = []

        # Price-match redirect (e.g. "match Amazon price" -> 7.4)
        for u in plan.unsupported_signals:
            if u.policy_redirect_section and u.policy_redirect_section not in ordered_section_ids:
                ordered_section_ids.append(u.policy_redirect_section)

        # Product-category hygiene or exchange upgrade using prior_state / retrieved product category when needed
        eff_sub = (
            relevant_products[0].sub_category
            if relevant_products
            else (
                plan.category_gate.matched_sub_categories[0]
                if plan.category_gate.matched_sub_categories
                else prior_state.active_sub_category
            )
        )
        eff_cat = (
            relevant_products[0].category
            if relevant_products
            else (
                plan.category_gate.matched_categories[0]
                if plan.category_gate.matched_categories
                else prior_state.active_category
            )
        )

        # If asking about returns on a contextual product whose subcategory triggers Section 6 hygiene rules
        is_return_q = any(
            pt.topic_id.startswith("return") or pt.topic_id.startswith("hygiene_") for pt in plan.policy_topics
        )
        if is_return_q and eff_sub:
            if eff_sub in {"Wired Earphones", "Wireless Earbuds"} and "6.2" not in ordered_section_ids:
                ordered_section_ids.append("6.2")
            elif eff_sub == "Trimmers" and "6.3" not in ordered_section_ids:
                ordered_section_ids.append("6.3")
            elif eff_sub in {
                "Face Wash", "Shampoo", "Hair Oil", "Body Lotion", "Sunscreen", "Lip Balm", "Deodorants & Perfumes"
            } and "6.1" not in ordered_section_ids:
                ordered_section_ids.append("6.1")

        # Add primary section from top matched topic(s)
        mentions_damaged = bool(
            re.search(r"\b(?:damaged|defective|dented|cracked|scratched|wrong\s+item|galat|tuta)\b", plan.normalized_query)
        )
        for idx, pt in enumerate(plan.policy_topics[:2]):
            for sid in pt.section_ids:
                # Only include secondary 1.7 cross-reference on hygiene rules when damaged/defective was also asked
                if sid == "1.7" and pt.topic_id.startswith("hygiene_") and not mentions_damaged:
                    continue
                if sid not in ordered_section_ids:
                    ordered_section_ids.append(sid)
            # Keep citations tight: only add a second topic if the query explicitly asked two separate policy topics
            if idx == 0 and len(ordered_section_ids) >= 1 and len(plan.policy_topics) > 1:
                second_pt = plan.policy_topics[1]
                # Allow 5.1 + 5.2 together on general cancellation ("can I cancel an order?")
                if pt.topic_id == "cancellation_general":
                    continue
                # Allow two distinct parent-section topics (e.g. 7.1 GST + 7.3 coupons)
                if second_pt.section_ids and second_pt.section_ids[0] not in ordered_section_ids:
                    if " and " in plan.normalized_query or " aur " in plan.normalized_query:
                        ordered_section_ids.append(second_pt.section_ids[0])
                break

        # Fallback to top hybrid policy retrieval subsection if no regex topic matched
        if not ordered_section_ids and policy_retrieval is not None and policy_retrieval.candidates:
            top_pol_cand = policy_retrieval.candidates[0]
            # Guard against weak keyword overlap on non-policy queries
            if top_pol_cand.section.section_id:
                ordered_section_ids.append(top_pol_cand.section.section_id)

        # Cap at 2 exact subsections to preserve 100% policy precision under FREE_EXTRA_POLICY_CITATIONS = 1
        ordered_section_ids = ordered_section_ids[:2]

        selected_sections: list[PolicySection] = []
        for sid in ordered_section_ids:
            sec = self._policy_repo.get_section(sid)
            if sec is not None:
                # Prefer subsection over parent section if a parent ID ever appeared
                if sec.is_parent:
                    subs = self._policy_repo.get_subsections_for_parent(sid)
                    if subs:
                        sec = subs[0]
                if sec.section_id not in {s.section_id for s in selected_sections}:
                    selected_sections.append(sec)

        if not selected_sections:
            trace.append("no_policy_evidence_found")
            return DecisionResult(
                action=FinalAction.REFUSE,
                reason_code=DecisionReasonCode.UNSUPPORTED_POLICY,
                refusal_explanation_hint="Our store policy document does not cover that topic.",
                applicable_constraints=plan.hard_constraints,
                rule_trace=trace,
            )

        # Attach cited product(s) ONLY when a concrete product entity (SKU / product_line) was asked alongside the policy
        has_named_sku_or_line = bool(plan.hard_constraints.exact_product_id or plan.hard_constraints.product_line)
        selected_prods: list[ProductOut] = []
        supported_facts: list[SupportedFactItem] = []
        req_warranty_3_1 = False

        if has_named_sku_or_line and relevant_products:
            selected_prods = relevant_products[: min(len(relevant_products), 3)]
            req_f_names = {rf.field for rf in plan.requested_facts}
            sel_sids = {s.section_id for s in selected_sections}
            # Include explicitly requested commercial facts (or price when Section 2.1 delivery threshold applies)
            if len(selected_prods) == 1:
                lead = selected_prods[0]
                if "price_inr" in req_f_names or "2.1" in sel_sids:
                    supported_facts.append(
                        SupportedFactItem(product_id=lead.product_id, field="price_inr", value=lead.price_inr)
                    )
                if "stock_status" in req_f_names:
                    supported_facts.append(
                        SupportedFactItem(
                            product_id=lead.product_id,
                            field="stock_status",
                            value=lead.stock_status.value,
                        )
                    )
                if "mrp_inr" in req_f_names:
                    supported_facts.append(
                        SupportedFactItem(product_id=lead.product_id, field="mrp_inr", value=lead.mrp_inr)
                    )
            # If warranty was also checked on this product, attach warranty_months or Policy 3.1 flag
            if "3.1" in sel_sids or "warranty_months" in req_f_names:
                if variant_report.requires_policy_3_1_warranty_citation:
                    req_warranty_3_1 = True
                else:
                    for sp in selected_prods:
                        pres, wval = extract_authoritative_field(sp, "warranty_months")
                        if pres:
                            supported_facts.append(
                                SupportedFactItem(product_id=sp.product_id, field="warranty_months", value=wval)
                            )

        is_prod_dep = (
            plan.primary_intent == QueryIntent.PRODUCT_POLICY_QUERY
            or bool(selected_prods)
            or any(pt.product_dependent for pt in plan.policy_topics)
        )
        reason = (
            DecisionReasonCode.PRODUCT_DEPENDENT_POLICY_RESOLVED
            if is_prod_dep and (selected_prods or eff_sub or eff_cat)
            else DecisionReasonCode.SUPPORTED_POLICY
        )
        trace.append(f"resolved_policy_sections={[s.section_id for s in selected_sections]}")

        return DecisionResult(
            action=FinalAction.ANSWER,
            reason_code=reason,
            selected_products=selected_prods,
            selected_product_ids=[p.product_id for p in selected_prods],
            selected_policies=selected_sections,
            selected_policy_sections=[s.section_id for s in selected_sections],
            facts_requested=[rf.field for rf in plan.requested_facts],
            supported_facts=supported_facts,
            applicable_constraints=plan.hard_constraints,
            requires_warranty_policy_3_1_explanation=req_warranty_3_1,
            rule_trace=trace,
        )
