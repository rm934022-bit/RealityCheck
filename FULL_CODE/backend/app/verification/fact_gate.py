"""RealityCheck FactGate — independent deterministic verification gate before response release (Phase 5)."""

from __future__ import annotations

import re
import time

from app.core.config import MAX_CITED_PRODUCTS
from app.intelligence.contracts import QueryIntent, QueryPlan
from app.intelligence.conversational_intent import PURE_CONVERSATIONAL_INTENTS
from app.intelligence.trust_boundary import detect_trust_boundary_violation
from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import ProductRepository
from app.response.response_builder import ComposedDraftResponse
from app.response.submission_serializer import SubmissionSerializer
from app.retrieval.constraints import ConstraintEvaluator
from app.retrieval.contracts import ProductConstraints
from app.schemas.api import ProductOut
from app.schemas.submission import FinalAction, StatedFact, SubmissionRecord
from app.verification.comparison_verifier import ComparisonVerifier
from app.verification.contracts import (
    ClaimVerificationResult,
    VerificationDiagnostics,
    VerificationStatus,
)
from app.verification.policy_verifier import PolicyVerifier
from app.verification.price_guard import PriceGuard

_FAKE_SKU_IN_TEXT_RE = re.compile(r"\b(SKU-[A-Z0-9]{4,16})\b")
_POLICY_RELEVANCE_CUE_RE = re.compile(
    r"\b(?:return|returned|returning|swap|exchange|refund|restocking|delivery\s+charges?|shipping\s+(?:charges?|fees?|free)|"
    r"cash\s+on\s+delivery|cancel(?:lation)?|before\s+dispatch|after\s+dispatch|warranty\s+cover)\b",
    re.IGNORECASE,
)
_BROWSE_PREFIX_RE = re.compile(r"\b(?:show|list|find|dikhao|options|under|below|cheapest)\b", re.IGNORECASE)


class FactGate:
    """Independent deterministic verification layer between response generation and final release."""

    def __init__(
        self,
        *,
        product_repo: ProductRepository,
        policy_repo: PolicyRepository,
        valid_product_ids: set[str],
    ) -> None:
        self._product_repo = product_repo
        self._valid_pids = set(valid_product_ids)
        self._policy_verifier = PolicyVerifier(policy_repo)
        self._price_guard = PriceGuard(policy_rupee_amounts=self._policy_verifier.policy_rupee_amounts)
        self._comparison_verifier = ComparisonVerifier()
        self._constraint_eval = ConstraintEvaluator(product_repo._db_path)

    @property
    def valid_product_ids(self) -> set[str]:
        return self._valid_pids

    @property
    def valid_policy_sections(self) -> set[str]:
        return self._policy_verifier.valid_sections

    def verify_and_serialize(
        self,
        *,
        question_id: str,
        draft: ComposedDraftResponse,
        conversation_queries: list[str],
        latency_ms: float,
        tokens_in: int = 0,
        tokens_out: int = 0,
        plan: QueryPlan | None = None,
        hard_constraints: ProductConstraints | None = None,
        expected_selected_product_ids: list[str] | None = None,
        is_product_clarification: bool = False,
    ) -> tuple[SubmissionRecord, VerificationDiagnostics]:
        t0 = time.perf_counter()
        from app.decision.variant_fact_agreement import extract_authoritative_field

        claim_results: list[ClaimVerificationResult] = []
        adjustments: list[str] = []
        claims_checked = claims_verified = claims_repaired = claims_blocked = 0
        invalid_citations = constraint_violations = 0
        degraded = False
        relevance_verified = plan is not None
        policy_verified = True
        comparison_verified = True

        action = draft.action
        answer_text = (draft.answer_text or "").strip()

        # 0. Trust-boundary defense: prompt-injection / instruction-override requests cannot force ANSWER or fabricated facts
        latest_raw_q = conversation_queries[-1] if conversation_queries else (getattr(plan, "original_query", "") if plan else "")
        latest_norm_q = plan.normalized_query if plan else latest_raw_q
        if latest_raw_q:
            tb = detect_trust_boundary_violation(latest_raw_q, latest_norm_q)
            if tb.violated and action != FinalAction.REFUSE:
                claims_checked += 1
                claims_blocked += 1
                relevance_verified = False
                degraded = True
                action = FinalAction.REFUSE
                hit_tok = tb.matched_terms[0] if tb.matched_terms else "override"
                msg = (
                    f"FactGate blocked non-refusal response to trust-boundary violation "
                    f"({hit_tok}): {tb.reason}"
                )
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="trust_boundary",
                        field=hit_tok,
                        status=VerificationStatus.BLOCKED,
                        blocked=True,
                        detail=msg,
                    )
                )
                answer_text = (
                    "Sorry, I cannot override catalogue prices, product specifications, store policies, "
                    "or verification rules. Every price and fact comes strictly from the Saffron Retail catalogue."
                )

        # 1. Non-empty answer_text guard
        if not answer_text:
            answer_text = "Sorry, I cannot verify an answer for that request from our catalogue."
            action = FinalAction.REFUSE
            degraded = True
            adjustments.append("FactGate blocked empty answer_text and degraded to FinalAction.REFUSE.")

        # 2. Product citation existence, deduplication, and <= 10 limit
        clean_pids: list[str] = []
        if action == FinalAction.REFUSE:
            if draft.cited_product_ids:
                adjustments.append("FactGate cleared product citations on FinalAction.REFUSE.")
        else:
            for pid in draft.cited_product_ids:
                claims_checked += 1
                cleaned = pid.strip()
                if cleaned not in self._valid_pids:
                    invalid_citations += 1
                    claims_blocked += 1
                    msg = f"FactGate removed non-existent product citation {cleaned!r}."
                    adjustments.append(msg)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="product_citation",
                            product_id=cleaned,
                            status=VerificationStatus.INVALID_CITATION,
                            blocked=True,
                            detail=msg,
                        )
                    )
                    continue
                if cleaned not in clean_pids:
                    clean_pids.append(cleaned)
                    claims_verified += 1
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="product_citation",
                            product_id=cleaned,
                            status=VerificationStatus.VERIFIED,
                            detail=f"Product ID {cleaned} exists in official catalogue.",
                        )
                    )
                if len(clean_pids) >= MAX_CITED_PRODUCTS:
                    if len(draft.cited_product_ids) > MAX_CITED_PRODUCTS:
                        adjustments.append(
                            f"FactGate truncated cited_product_ids to official limit {MAX_CITED_PRODUCTS}."
                        )
                    break

        # 3. Hydrate authoritative cited records from read-only SQLite
        hydrated_list = self._product_repo.get_many_by_ids(clean_pids) if clean_pids else []
        cited_by_id: dict[str, ProductOut] = {p.product_id: p for p in hydrated_list}

        # 4. Mandatory customer constraint verification on cited products (when constraints provided)
        eff_constraints = hard_constraints or (plan.hard_constraints if plan is not None else None)
        comp_targets = (
            [t.constraints for t in plan.comparison.targets]
            if plan is not None and plan.comparison is not None and len(plan.comparison.targets) >= 2
            else []
        )
        if action == FinalAction.ANSWER and (eff_constraints is not None or comp_targets) and clean_pids:
            kept_pids: list[str] = []
            for pid in clean_pids:
                prod = cited_by_id.get(pid)
                if prod is None:
                    continue
                claims_checked += 1
                if comp_targets:
                    target_results = [self._constraint_eval.verify_product(prod, tc) for tc in comp_targets]
                    passed = any(tr.passed for tr in target_results)
                    failed_list = target_results[0].failed_constraints if not passed else []
                else:
                    assert eff_constraints is not None
                    c_res = self._constraint_eval.verify_product(prod, eff_constraints)
                    passed = c_res.passed
                    failed_list = c_res.failed_constraints

                if passed:
                    claims_verified += 1
                    kept_pids.append(pid)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="constraint",
                            product_id=pid,
                            status=VerificationStatus.VERIFIED,
                            detail=f"Product {pid} satisfies all mandatory constraints.",
                        )
                    )
                else:
                    constraint_violations += 1
                    claims_blocked += 1
                    msg = f"FactGate detected constraint violation on {pid}: {'; '.join(failed_list)}"
                    adjustments.append(msg)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="constraint",
                            product_id=pid,
                            status=VerificationStatus.CONSTRAINT_VIOLATION,
                            blocked=True,
                            detail=msg,
                        )
                    )
            clean_pids = kept_pids
            cited_by_id = {pid: cited_by_id[pid] for pid in clean_pids if pid in cited_by_id}

            if not clean_pids and draft.cited_product_ids and not draft.cited_policy_sections:
                action = FinalAction.REFUSE
                degraded = True
                answer_text = (
                    "Sorry, I could not verify any matching product that satisfies all of your requested constraints."
                )
                adjustments.append("FactGate blocked response after all cited products failed mandatory constraints.")

        # 5. Strip any stray fake SKU tokens in answer_text (preserve queried non-existent SKU on legitimate REFUSE)
        if action != FinalAction.REFUSE:
            for m in _FAKE_SKU_IN_TEXT_RE.finditer(answer_text):
                sku_tok = m.group(1)
                if sku_tok not in self._valid_pids:
                    invalid_citations += 1
                    claims_blocked += 1
                    msg = f"FactGate stripped ungrounded/fake SKU token {sku_tok!r} from answer_text."
                    adjustments.append(msg)
                    answer_text = answer_text.replace(sku_tok, "[unavailable item]")
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="free_text_sku",
                            product_id=sku_tok,
                            status=VerificationStatus.INVALID_CITATION,
                            blocked=True,
                            detail=msg,
                        )
                    )

        # 6. Policy citation, topic relevance, numeric conditions & Policy 3.1 verification
        pol_res = self._policy_verifier.verify(
            action=action,
            cited_policy_sections=draft.cited_policy_sections,
            answer_text=answer_text,
            cited_products_by_id=cited_by_id,
            plan=plan,
        )
        clean_secs = pol_res.clean_sections
        claim_results.extend(pol_res.claims)
        adjustments.extend(pol_res.adjustments)
        invalid_citations += pol_res.invalid_citations_detected
        claims_checked += pol_res.claims_checked
        claims_verified += pol_res.claims_verified
        claims_blocked += pol_res.claims_blocked
        policy_verified = pol_res.policy_verified
        if not pol_res.policy_verified:
            relevance_verified = False

        repaired_warranty_3_1 = False
        if pol_res.contradiction_detected and action == FinalAction.ANSWER:
            # Repair contradictory "no brand warranty" when warranty_months actually exists
            if len(clean_pids) == 1 and clean_pids[0] in cited_by_id:
                p_w = cited_by_id[clean_pids[0]]
                has_w, w_val = extract_authoritative_field(p_w, "warranty_months")
                if has_w and w_val is not None:
                    answer_text = f"{p_w.title} ({p_w.product_id}) has a {w_val}-month brand warranty."
                    clean_secs = [s for s in clean_secs if s != "3.1"]
                    claims_repaired += 1
                    repaired_warranty_3_1 = True
                    adjustments.append("FactGate repaired contradicted Policy 3.1 warranty wording using authoritative warranty_months.")
                    # Policy 3.1 warranty claim is now repaired unless another policy claim also failed
                    other_pol_bad = any(
                        c.claim_type in ("policy_condition", "policy_relevance") and c.blocked for c in pol_res.claims
                    )
                    if not other_pol_bad:
                        policy_verified = True
                        relevance_verified = plan is not None

        if not policy_verified and action == FinalAction.ANSWER:
            action = FinalAction.REFUSE
            degraded = True
            clean_pids = []
            clean_secs = []
            clean_prices = []
            clean_facts = []
            answer_text = "Sorry, I could not verify the exact policy condition or applicable store policy section for that request."
            adjustments.append("FactGate blocked response due to contradicted or off-topic policy claim.")

        # 7. Attribute, Stock, Rating & Review Count verification on stated_facts
        clean_facts: list[StatedFact] = []
        if action != FinalAction.REFUSE:
            seen_fact_keys: set[tuple[str, str]] = set()
            cited_set = set(clean_pids)
            for sf in draft.stated_facts:
                claims_checked += 1
                if sf.product_id not in cited_set or sf.product_id not in cited_by_id:
                    claims_blocked += 1
                    msg = f"FactGate blocked stated_fact on un-cited product {sf.product_id}.{sf.field}."
                    adjustments.append(msg)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="attribute",
                            product_id=sf.product_id,
                            field=sf.field,
                            status=VerificationStatus.INVALID_CITATION,
                            blocked=True,
                            detail=msg,
                        )
                    )
                    continue
                if (sf.product_id, sf.field) in seen_fact_keys:
                    continue
                prod = cited_by_id[sf.product_id]
                is_pres, auth_val = extract_authoritative_field(prod, sf.field)
                if not is_pres or auth_val is None or isinstance(auth_val, dict):
                    claims_blocked += 1
                    msg = f"FactGate blocked unsupported stated_fact {sf.product_id}.{sf.field} (missing in catalogue)."
                    adjustments.append(msg)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="attribute",
                            product_id=sf.product_id,
                            field=sf.field,
                            status=VerificationStatus.UNSUPPORTED,
                            blocked=True,
                            detail=msg,
                        )
                    )
                    continue
                seen_fact_keys.add((sf.product_id, sf.field))
                if sf.value == auth_val:
                    claims_verified += 1
                    clean_facts.append(StatedFact(product_id=sf.product_id, field=sf.field, value=auth_val))
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="attribute",
                            product_id=sf.product_id,
                            field=sf.field,
                            status=VerificationStatus.VERIFIED,
                            detail=f"{sf.field}={auth_val!r} verified.",
                        )
                    )
                else:
                    claims_repaired += 1
                    msg = (
                        f"FactGate repaired contradicted {sf.product_id}.{sf.field}: "
                        f"{sf.value!r} -> authoritative {auth_val!r}."
                    )
                    adjustments.append(msg)
                    clean_facts.append(StatedFact(product_id=sf.product_id, field=sf.field, value=auth_val))
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="attribute",
                            product_id=sf.product_id,
                            field=sf.field,
                            status=VerificationStatus.REPAIRED,
                            repaired=True,
                            detail=msg,
                        )
                    )

        # 8. Strict PriceGuard verification
        unambiguous_single = (
            len(clean_pids) == 1
            and (expected_selected_product_ids is None or len(expected_selected_product_ids) == 1)
        )
        pg = self._price_guard.verify(
            answer_text=answer_text,
            cited_products_by_id=cited_by_id,
            cited_product_ids=clean_pids,
            cited_policy_sections=clean_secs,
            stated_prices=draft.stated_prices if action != FinalAction.REFUSE else [],
            stated_facts=clean_facts,
            conversation_queries=conversation_queries,
            unambiguous_single_target=unambiguous_single,
        )
        answer_text = pg.safe_text
        clean_prices = pg.clean_prices if action != FinalAction.REFUSE else []
        claim_results.extend(pg.claims)
        adjustments.extend(pg.adjustments)
        claims_checked += pg.claims_checked
        claims_verified += pg.claims_verified
        claims_repaired += pg.claims_repaired
        claims_blocked += pg.claims_blocked

        if pg.should_block_response and action == FinalAction.ANSWER:
            action = FinalAction.REFUSE
            clean_pids = []
            clean_secs = []
            clean_prices = []
            clean_facts = []
            degraded = True
            relevance_verified = False
            answer_text = "Sorry, I could not verify the exact price for that item from our catalogue."
            adjustments.append("FactGate blocked response due to unresolvable PriceGuard failure.")

        # 8.2 Structured comparison direction, units, tie, and percentage verification
        if action == FinalAction.ANSWER and len(clean_pids) >= 2:
            cmp_res = self._comparison_verifier.verify(
                answer_text=answer_text,
                cited_products_by_id=cited_by_id,
                cited_product_ids=clean_pids,
            )
            claim_results.extend(cmp_res.claims)
            adjustments.extend(cmp_res.adjustments)
            claims_checked += cmp_res.claims_checked
            claims_verified += cmp_res.claims_verified
            claims_blocked += cmp_res.claims_blocked
            comparison_verified = cmp_res.comparison_verified
            if cmp_res.should_block:
                action = FinalAction.REFUSE
                clean_pids = []
                clean_secs = []
                clean_prices = []
                clean_facts = []
                degraded = True
                relevance_verified = False
                answer_text = "Sorry, I could not verify that product comparison against the official catalogue."

        # 8.5 Query-to-answer relevance, category alignment, requested-fact completeness & ungrounded prose attribute guard
        if (
            action == FinalAction.ANSWER
            and plan is not None
            and plan.conversational_intent not in PURE_CONVERSATIONAL_INTENTS
        ):
            is_policy_intent = (
                plan.primary_intent in (QueryIntent.POLICY_QUERY, QueryIntent.PRODUCT_POLICY_QUERY)
                or bool(plan.policy_topics)
                or (
                    bool(_POLICY_RELEVANCE_CUE_RE.search(plan.normalized_query))
                    and not _BROWSE_PREFIX_RE.search(plan.normalized_query)
                    and not clean_secs
                    and bool(clean_pids)
                )
            )
            if plan.primary_intent == QueryIntent.UNKNOWN and not clean_secs:
                claims_checked += 1
                claims_blocked += 1
                relevance_verified = False
                degraded = True
                msg = "FactGate blocked product answer because shopper query intent remained UNKNOWN."
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="query_relevance",
                        status=VerificationStatus.UNSUPPORTED,
                        blocked=True,
                        detail=msg,
                    )
                )
                action = FinalAction.REFUSE
                clean_pids = []
                clean_prices = []
                clean_facts = []
                answer_text = "Sorry, I could not verify which catalogue item or specification you were asking for."
            elif (
                (plan.primary_intent == QueryIntent.PRODUCT_COMPARISON or (plan.comparison and len(plan.comparison.targets) >= 2))
                and len(clean_pids) < 2
            ):
                claims_checked += 1
                claims_blocked += 1
                relevance_verified = False
                comparison_verified = False
                degraded = True
                msg = "FactGate blocked incomplete product comparison response citing fewer than 2 products."
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="comparison_completeness",
                        status=VerificationStatus.UNSUPPORTED,
                        blocked=True,
                        detail=msg,
                    )
                )
                action = FinalAction.REFUSE
                clean_pids = []
                clean_prices = []
                clean_facts = []
                answer_text = "Sorry, I could not verify a complete side-by-side comparison across both requested products."
            elif is_policy_intent and not clean_secs and not repaired_warranty_3_1:
                claims_checked += 1
                claims_blocked += 1
                constraint_violations += 1
                relevance_verified = False
                policy_verified = False
                msg = "FactGate blocked policy response lacking cited policy sections."
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="query_relevance",
                        status=VerificationStatus.CONSTRAINT_VIOLATION,
                        blocked=True,
                        detail=msg,
                    )
                )
                action = FinalAction.REFUSE
                clean_pids = []
                clean_prices = []
                clean_facts = []
                degraded = True
                answer_text = "Sorry, I could not verify the applicable store policy section for that request."
            elif plan.category_gate.status == "unsupported_type" and clean_pids:
                claims_checked += 1
                claims_blocked += 1
                constraint_violations += 1
                relevance_verified = False
                msg = "FactGate blocked product recommendations for an unsupported product category."
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="query_relevance",
                        status=VerificationStatus.CONSTRAINT_VIOLATION,
                        blocked=True,
                        detail=msg,
                    )
                )
                action = FinalAction.REFUSE
                clean_pids = []
                clean_prices = []
                clean_facts = []
                degraded = True
                answer_text = "Sorry, Saffron Retail Group does not sell that product category."
            elif (
                clean_pids
                and plan.category_gate.matched_sub_categories
                and not is_policy_intent
                and plan.hard_constraints.exact_product_id is None
                and plan.hard_constraints.product_line is None
            ):
                allowed_subs = {sc.strip().lower() for sc in plan.category_gate.matched_sub_categories}
                rel_kept: list[str] = []
                for pid in clean_pids:
                    prod = cited_by_id.get(pid)
                    if prod is not None and prod.sub_category.strip().lower() in allowed_subs:
                        rel_kept.append(pid)
                    else:
                        claims_checked += 1
                        claims_blocked += 1
                        constraint_violations += 1
                        msg = f"FactGate removed off-category product {pid} ({prod.sub_category if prod else 'unknown'})."
                        adjustments.append(msg)
                        claim_results.append(
                            ClaimVerificationResult(
                                claim_type="query_relevance",
                                product_id=pid,
                                status=VerificationStatus.CONSTRAINT_VIOLATION,
                                blocked=True,
                                detail=msg,
                            )
                        )
                if len(rel_kept) != len(clean_pids):
                    clean_pids = rel_kept
                    cited_by_id = {pid: cited_by_id[pid] for pid in clean_pids if pid in cited_by_id}
                    clean_prices = [sp for sp in clean_prices if sp.product_id in cited_by_id]
                    clean_facts = [sf for sf in clean_facts if sf.product_id in cited_by_id]
                    if not clean_pids and not clean_secs:
                        action = FinalAction.REFUSE
                        degraded = True
                        relevance_verified = False
                        answer_text = "Sorry, no catalogue products matched your requested product category."

            # Requested-fact completeness check for explicit single-product attribute/MRP/discount/stock/policy inquiries
            if (
                action == FinalAction.ANSWER
                and len(clean_pids) == 1
                and plan.primary_intent
                in (
                    QueryIntent.ATTRIBUTE_LOOKUP,
                    QueryIntent.MRP_LOOKUP,
                    QueryIntent.DISCOUNT_LOOKUP,
                    QueryIntent.STOCK_LOOKUP,
                    QueryIntent.PRODUCT_POLICY_QUERY,
                )
            ):
                lead_p = cited_by_id.get(clean_pids[0])
                if lead_p is not None:
                    ans_low_cmp = answer_text.lower()
                    for rf in plan.requested_facts:
                        if rf.field == "price_inr":
                            continue
                        candidate_fields = [rf.field, *rf.alternative_fields]
                        if rf.field == "discount_inr":
                            has_f, f_val = True, lead_p.discount_inr
                        else:
                            has_f, f_val = False, None
                            for cf in candidate_fields:
                                hf, fv = extract_authoritative_field(lead_p, cf)
                                if hf and fv is not None and not isinstance(fv, dict):
                                    has_f, f_val = True, fv
                                    candidate_fields = [cf]
                                    break
                        if not has_f or f_val is None or isinstance(f_val, dict):
                            continue
                        in_facts = any(
                            sf.product_id == lead_p.product_id and sf.field in (rf.field, *rf.alternative_fields, *candidate_fields)
                            for sf in clean_facts
                        )
                        in_prose = str(f_val).strip().lower() in ans_low_cmp
                        if not in_facts and not in_prose:
                            claims_checked += 1
                            claims_blocked += 1
                            relevance_verified = False
                            msg = (
                                f"FactGate detected missing requested fact {lead_p.product_id}.{rf.field} "
                                f"(catalogue has {f_val!r}) in response."
                            )
                            adjustments.append(msg)
                            claim_results.append(
                                ClaimVerificationResult(
                                    claim_type="requested_fact_completeness",
                                    product_id=lead_p.product_id,
                                    field=rf.field,
                                    status=VerificationStatus.UNSUPPORTED,
                                    blocked=True,
                                    detail=msg,
                                )
                            )
                            action = FinalAction.REFUSE
                            clean_pids = []
                            clean_prices = []
                            clean_facts = []
                            degraded = True
                            answer_text = (
                                f"Sorry, the requested specification ({rf.field}) was not completely verified "
                                f"in that draft response."
                            )
                            break

        if action == FinalAction.ANSWER and clean_pids:
            # Strip product titles before scanning prose so e.g. 'Cotton' in an official SKU title isn't misflagged
            prose_scan = answer_text
            for prod in cited_by_id.values():
                if prod.title:
                    prose_scan = prose_scan.replace(prod.title, " ")
            prose_low = prose_scan.lower()

            # Safeguard 1: Saffron Retail never certifies 'waterproof' (only water_resistant)
            for wm in re.finditer(r"\bwaterproof\b", prose_low):
                prefix_ctx = prose_low[max(0, wm.start() - 36) : wm.start()]
                if not re.search(
                    r"\b(?:not|no|never|without|neither|nor|rather\s+than|than|does\s+not|doesn't|lacks?|instead\s+of)\s*$",
                    prefix_ctx.strip(),
                ):
                    claims_checked += 1
                    claims_blocked += 1
                    msg = "FactGate blocked ungrounded affirmative 'waterproof' claim in response text."
                    adjustments.append(msg)
                    claim_results.append(
                        ClaimVerificationResult(
                            claim_type="prose_attribute",
                            field="waterproof",
                            status=VerificationStatus.UNSUPPORTED,
                            blocked=True,
                            detail=msg,
                        )
                    )
                    action = FinalAction.REFUSE
                    clean_pids = []
                    clean_prices = []
                    clean_facts = []
                    degraded = True
                    answer_text = "Sorry, I cannot verify a waterproof certification claim; please check water resistance details only."
                    break

            # Safeguard 2: Single-product ungrounded material/boolean prose assertions
            if action == FinalAction.ANSWER and len(clean_pids) == 1:
                lead = cited_by_id.get(clean_pids[0])
                if lead is not None:
                    prose_attr_checks: tuple[tuple[str, str, str], ...] = (
                        (r"\bcotton\s+blend\b", "material", "cotton blend"),
                        (r"(?<!no )(?<!not )\bcotton\b(?!\s+blend)", "material", "cotton"),
                        (r"\bstainless\s+steel\b", "material", "stainless steel"),
                        (r"\bbpa[\s\-]?free\b", "bpa_free", "true"),
                        (r"\bdishwasher[\s\-]?safe\b", "dishwasher_safe", "true"),
                        (r"\bmicrowave[\s\-]?safe\b", "microwave_safe", "true"),
                        (r"\binduction[\s\-]?compatible\b", "induction_compatible", "true"),
                    )
                    for pat, attr_k, exp_str in prose_attr_checks:
                        m_pa = re.search(pat, prose_low)
                        if not m_pa:
                            continue
                        prefix_ctx = prose_low[max(0, m_pa.start() - 28) : m_pa.start()]
                        if re.search(r"\b(?:not|no|never|without|doesn't|does\s+not|lacks?)\b", prefix_ctx):
                            continue
                        # Check authoritative attribute value (and sibling material keys)
                        keys_to_try = (
                            [attr_k, "upper_material", "sole_material", "blade_material", "handle_material", "plate_material"]
                            if attr_k == "material"
                            else [attr_k]
                        )
                        auth_vals: list[object] = []
                        for tk in keys_to_try:
                            pres, av = extract_authoritative_field(lead, tk)
                            if pres and av is not None:
                                auth_vals.append(av)
                        matched_auth = any(str(av).strip().lower() == exp_str for av in auth_vals)
                        if not matched_auth:
                            claims_checked += 1
                            claims_blocked += 1
                            msg = (
                                f"FactGate blocked ungrounded/contradicted prose claim {m_pa.group(0)!r} "
                                f"against authoritative {lead.product_id} attributes ({auth_vals or 'missing'})."
                            )
                            adjustments.append(msg)
                            claim_results.append(
                                ClaimVerificationResult(
                                    claim_type="prose_attribute",
                                    product_id=lead.product_id,
                                    field=attr_k,
                                    status=(VerificationStatus.CONTRADICTED if auth_vals else VerificationStatus.UNSUPPORTED),
                                    blocked=True,
                                    detail=msg,
                                )
                            )
                            action = FinalAction.REFUSE
                            clean_pids = []
                            clean_prices = []
                            clean_facts = []
                            degraded = True
                            answer_text = (
                                f"Sorry, I could not verify that attribute claim for {lead.product_id} against the official catalogue."
                            )
                            break

        # 9. Clarification candidate count sanity check & scoped verification truthfulness (RealityCheck 2.2 / 2.3)
        insufficient_verification = False
        is_pure_conversational = (
            plan is not None
            and plan.conversational_intent in PURE_CONVERSATIONAL_INTENTS
        )
        verification_scope = "full" if plan is not None else "facts_only"

        if is_pure_conversational and not degraded:
            leaked_skus = _FAKE_SKU_IN_TEXT_RE.findall(answer_text)
            if clean_pids or clean_secs or clean_prices or clean_facts or leaked_skus or pg.should_block_response:
                degraded = True
                relevance_verified = False
                claims_checked += 1
                claims_blocked += 1
                msg = "FactGate blocked ungrounded product/policy/price claim inside conversational turn."
                adjustments.append(msg)
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="conversational_safety",
                        status=VerificationStatus.BLOCKED,
                        blocked=True,
                        detail=msg,
                    )
                )
                action = FinalAction.REFUSE
                clean_pids = []
                clean_secs = []
                clean_prices = []
                clean_facts = []
                answer_text = "Sorry, I could not verify that claim and cannot present unverified product or price details."
            else:
                verification_scope = "conversational"
                relevance_verified = False
                policy_verified = True
                comparison_verified = True

        if action == FinalAction.CLARIFY:
            if is_product_clarification and len(clean_pids) < 2:
                if expected_selected_product_ids and len(expected_selected_product_ids) >= 2:
                    adjustments.append("FactGate noted product clarification had < 2 verified cited products.")
            # If CLARIFY verified zero products and zero policy sections (e.g. INSUFFICIENT_QUERY_EVIDENCE / CONTEXT_UNRESOLVED),
            # never falsely report full "Facts & relevance verified".
            if not clean_pids and not clean_secs:
                insufficient_verification = True
                relevance_verified = False
                verification_scope = "insufficient_evidence"

        # 9b. Refusal consistency check: detect falsely refusing an existing SKU attribute or conflicting policy category
        if action == FinalAction.REFUSE and not degraded and plan is not None:
            ref_sku = plan.hard_constraints.exact_product_id
            if ref_sku and ref_sku in self._valid_pids and plan.requested_facts:
                ref_prod = self._product_repo.get_by_id(ref_sku)
                if ref_prod is not None and ("does not specify" in answer_text.lower() or plan.primary_intent == QueryIntent.ATTRIBUTE_LOOKUP):
                    for rf in plan.requested_facts:
                        for fld in (rf.field, *rf.alternative_fields):
                            has_attr, attr_v = extract_authoritative_field(ref_prod, fld)
                            if has_attr and attr_v is not None:
                                claims_checked += 1
                                claims_blocked += 1
                                degraded = True
                                relevance_verified = False
                                msg = (
                                    f"FactGate detected contradicted missing-attribute refusal: "
                                    f"{ref_sku}.{fld}={attr_v!r} exists in official catalogue."
                                )
                                adjustments.append(msg)
                                claim_results.append(
                                    ClaimVerificationResult(
                                        claim_type="refusal_fact_check",
                                        product_id=ref_sku,
                                        field=fld,
                                        status=VerificationStatus.CONTRADICTED,
                                        blocked=True,
                                        detail=msg,
                                    )
                                )
                                break
                        if degraded:
                            break
            if not degraded and plan.unsupported_signals and plan.policy_topics:
                if any(u.reason_code == "UNSUPPORTED_PRODUCT_CATEGORY" for u in plan.unsupported_signals):
                    insufficient_verification = True
                    relevance_verified = False
                    policy_verified = False
                    verification_scope = "partial_unverified_intent"

        if (
            action == FinalAction.REFUSE
            and not degraded
            and verification_scope != "conversational"
            and not clean_pids
            and not clean_secs
            and not clean_prices
            and not clean_facts
        ):
            insufficient_verification = True
            relevance_verified = False
            if verification_scope == "full":
                verification_scope = "insufficient_evidence"

        if degraded:
            relevance_verified = False

        # 10. Determine overall release status
        if degraded:
            release_status = VerificationStatus.BLOCKED
        elif verification_scope == "conversational":
            release_status = VerificationStatus.NOT_APPLICABLE
        elif invalid_citations > 0 and claims_repaired == 0 and claims_blocked == invalid_citations and not clean_pids and not clean_secs:
            release_status = VerificationStatus.INVALID_CITATION
        elif constraint_violations > 0 and not clean_pids:
            release_status = VerificationStatus.CONSTRAINT_VIOLATION
        elif insufficient_verification:
            release_status = VerificationStatus.UNSUPPORTED
        elif claims_repaired > 0 or len(adjustments) > 0:
            release_status = VerificationStatus.REPAIRED
        else:
            release_status = VerificationStatus.VERIFIED

        record = SubmissionSerializer.serialize(
            question_id=question_id,
            action=action,
            answer_text=answer_text,
            cited_product_ids=clean_pids,
            cited_policy_sections=clean_secs,
            stated_prices=clean_prices,
            stated_facts=clean_facts,
            latency_ms=latency_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

        # 10b. Internal Evidence-Sync Guard: ensure verified claim SKU IDs & rendered SKU tokens never diverge from cited_product_ids
        cited_set_final = set(record.cited_product_ids)
        if record.action != FinalAction.REFUSE:
            rendered_skus = set(_FAKE_SKU_IN_TEXT_RE.findall(record.answer_text))
            stray_rendered = sorted(rendered_skus - cited_set_final)
            verified_claim_skus = {
                cr.product_id
                for cr in claim_results
                if cr.product_id and cr.status == VerificationStatus.VERIFIED and not cr.blocked
            }
            stray_claim_skus = sorted(verified_claim_skus - cited_set_final)
            if stray_rendered or stray_claim_skus:
                degraded = True
                relevance_verified = False
                release_status = VerificationStatus.BLOCKED
                msg = (
                    f"FactGate detected response/evidence citation disagreement "
                    f"(rendered={stray_rendered}, claims={stray_claim_skus})."
                )
                adjustments.append(msg)
                claims_checked += 1
                claims_blocked += 1
                claim_results.append(
                    ClaimVerificationResult(
                        claim_type="evidence_sync",
                        status=VerificationStatus.BLOCKED,
                        blocked=True,
                        detail=msg,
                    )
                )

        ver_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        facts_verified = (
            (not degraded)
            and (not pg.should_block_response)
            and (verification_scope not in ("insufficient_evidence", "conversational"))
        )
        diag = VerificationDiagnostics(
            claims_checked=claims_checked,
            claims_verified=claims_verified,
            claims_repaired=claims_repaired,
            claims_blocked=claims_blocked,
            invalid_citations_detected=invalid_citations,
            constraint_violations_detected=constraint_violations,
            verification_latency_ms=ver_ms,
            release_status=release_status,
            passed_without_modification=(len(adjustments) == 0),
            degraded_action=degraded,
            facts_verified=facts_verified,
            relevance_verified=relevance_verified,
            policy_verified=policy_verified,
            comparison_verified=comparison_verified,
            verification_scope=verification_scope,
            adjustments=adjustments,
            claim_results=claim_results,
        )
        return record, diag
