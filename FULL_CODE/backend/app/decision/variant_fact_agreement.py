"""VariantFactAgreementEngine evaluating fact agreement over the complete relevant candidate set."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.conversation.clarification_manager import ClarificationManager

from app.decision.contracts import PerFactVariantStatus, VariantAgreementReport
from app.intelligence.contracts import ExclusionConstraint, QueryPlan, RequestedFact
from app.repositories.product_repository import ProductRepository
from app.retrieval.contracts import RetrievalResult
from app.schemas.api import ProductOut


def extract_authoritative_field(product: ProductOut, field: str) -> tuple[bool, Any]:
    """Extract (is_present_and_non_null, value) strictly from authoritative ProductOut fields."""
    top_fields = {
        "price_inr": product.price_inr,
        "mrp_inr": product.mrp_inr,
        "discount_inr": product.discount_inr,
        "stock_status": product.stock_status.value,
        "rating": product.rating,
        "review_count": product.review_count,
        "brand": product.brand,
        "category": product.category,
        "sub_category": product.sub_category,
        "title": product.title,
    }
    if field in top_fields:
        val = top_fields[field]
        return (val is not None), val
    if field in product.attributes:
        val = product.attributes[field]
        return (val is not None), val
    return False, None


def _violates_exclusion(product: ProductOut, ex: ExclusionConstraint) -> bool:
    v_low = str(ex.excluded_value).lower()
    if ex.field == "product_id":
        return product.product_id.lower() == v_low
    if ex.field == "brand":
        return product.brand.lower() == v_low
    if ex.field == "colour":
        return str(product.attributes.get("colour", "")).lower() == v_low
    if ex.field == "material":
        return any(
            str(product.attributes.get(mk, "")).lower() == v_low
            for mk in ("material", "upper_material", "sole_material", "blade_material", "handle_material", "plate_material")
        )
    if ex.field in product.attributes:
        aval = product.attributes[ex.field]
        if ex.excluded_value in ("any_fragrance", "any_warranty"):
            return aval is not None and aval != "" and aval != 0
        if isinstance(aval, bool) and isinstance(ex.excluded_value, bool):
            return aval is ex.excluded_value
        return str(aval).lower() == v_low
    return False


class VariantFactAgreementEngine:
    """Evaluates variant agreement across the complete relevant matching set (Section 11)."""

    def __init__(
        self,
        product_repo: ProductRepository,
        clarification_manager: ClarificationManager | None = None,
    ) -> None:
        from app.conversation.clarification_manager import ClarificationManager

        self._product_repo = product_repo
        self._clarification_mgr = clarification_manager or ClarificationManager()

    def evaluate(
        self,
        *,
        plan: QueryPlan,
        retrieval: RetrievalResult | None,
    ) -> tuple[list[ProductOut], VariantAgreementReport]:
        if retrieval is None or retrieval.eligible_candidate_count == 0:
            return [], VariantAgreementReport()

        relevant_products = self._select_complete_relevant_variants(plan=plan, retrieval=retrieval)
        if not relevant_products:
            return [], VariantAgreementReport()

        titles = [p.title.strip().lower() for p in relevant_products]
        identical_title_collision = len(relevant_products) > len(set(titles))
        diff_fields = self._clarification_mgr.find_differentiating_fields(relevant_products)

        facts_to_check: list[RequestedFact] = list(plan.requested_facts)
        if not facts_to_check:
            facts_to_check = [
                RequestedFact(field="price_inr"),
                RequestedFact(field="stock_status"),
            ]

        statuses: list[PerFactVariantStatus] = []
        all_agree = True
        any_disagree = False
        any_all_missing = False
        needs_warranty_3_1 = False

        for rf in facts_to_check:
            # Resolve alternative attribute keys (e.g. material vs upper_material on Footwear)
            candidate_fields = [rf.field, *rf.alternative_fields]
            chosen_fld = self._pick_populated_field(relevant_products, candidate_fields)

            distinct_vals: list[Any] = []
            present = 0
            missing = 0
            for prod in relevant_products:
                is_pres, val = extract_authoritative_field(prod, chosen_fld)
                if not is_pres:
                    missing += 1
                else:
                    present += 1
                    if not any(self._same_fact_val(val, dv) for dv in distinct_vals):
                        distinct_vals.append(val)

            if present == 0:
                if chosen_fld == "warranty_months":
                    st = "warranty_absent_policy_3_1"
                    needs_warranty_3_1 = True
                else:
                    st = "all_missing"
                    all_agree = False
                    any_all_missing = True
            elif len(relevant_products) == 1:
                st = "single_variant"
            elif missing > 0:
                # One variant has the requested attribute and another does not -> incomplete agreement!
                st = "incomplete_some_missing"
                all_agree = False
                any_disagree = True
            elif len(distinct_vals) == 1:
                st = "all_agree"
            else:
                st = "disagree_values"
                all_agree = False
                any_disagree = True

            statuses.append(
                PerFactVariantStatus(
                    field=chosen_fld,
                    status=st,  # type: ignore[arg-type]
                    distinct_values=distinct_vals,
                    present_count=present,
                    missing_count=missing,
                )
            )

        report = VariantAgreementReport(
            relevant_variant_count=len(relevant_products),
            relevant_product_ids=[p.product_id for p in relevant_products],
            identical_title_collision=identical_title_collision,
            differentiating_fields=diff_fields,
            fact_statuses=statuses,
            all_requested_facts_agree=all_agree,
            any_requested_fact_disagrees=any_disagree,
            any_requested_fact_all_missing=any_all_missing,
            requires_policy_3_1_warranty_citation=needs_warranty_3_1,
        )
        return relevant_products, report

    def _select_complete_relevant_variants(
        self,
        *,
        plan: QueryPlan,
        retrieval: RetrievalResult,
    ) -> list[ProductOut]:
        """Hydrate and narrow the complete eligible candidate set to genuinely matching variants."""
        ranked_by_id = {c.product_id: c.product for c in retrieval.ranked_candidates}

        # Superlative queries already compute ties over the full eligible pool in Phase 2
        if plan.superlative is not None and retrieval.ranked_candidates:
            tie_ids = retrieval.superlative_tie_product_ids or [retrieval.ranked_candidates[0].product_id]
            hydrated = self._hydrate_preserving_rank_order(tie_ids, ranked_by_id)
            return [p for p in hydrated if not any(_violates_exclusion(p, ex) for ex in plan.exclusions)]

        # Hydrate up to 250 eligible products (or ranked_candidates if unconstrained broad pool > 250)
        elig_ids = list(retrieval.eligible_product_ids)
        if elig_ids and len(elig_ids) <= 250:
            # Put ranked_candidates first so top RRF items lead presentation order, followed by remaining eligible IDs
            ranked_first = [c.product_id for c in retrieval.ranked_candidates if c.product_id in set(elig_ids)]
            seen = set(ranked_first)
            ordered_ids = ranked_first + [pid for pid in elig_ids if pid not in seen]
            pool = self._hydrate_preserving_rank_order(ordered_ids, ranked_by_id)
        else:
            pool = [c.product for c in retrieval.ranked_candidates]

        if plan.exclusions:
            pool = [p for p in pool if not any(_violates_exclusion(p, ex) for ex in plan.exclusions)]

        if len(pool) <= 1:
            return pool

        # Narrow by explicit distinguishing string attribute values mentioned in the query
        # (e.g. 'USB-C' vs '3.5mm', 'table' vs 'pedestal' fan, 'steam' vs 'dry' iron, 'outer lid' vs 'inner lid')
        # while NEVER narrowing on an attribute whose value is being verified as a polar question ('is this cotton?').
        verif_fields = {rf.field for rf in plan.requested_facts if rf.is_verification_question}
        q_norm = plan.normalized_query.lower()
        orig_low = plan.original_query.lower()

        diff_keys = self._clarification_mgr.find_differentiating_fields(pool)
        for dk in diff_keys:
            if dk in verif_fields or dk in ("price_inr", "stock_status", "product_id"):
                continue
            distinct_str_vals: dict[str, list[ProductOut]] = {}
            for prod in pool:
                _, raw_v = extract_authoritative_field(prod, dk)
                if isinstance(raw_v, str) and len(raw_v.strip()) >= 3:
                    distinct_str_vals.setdefault(raw_v.strip().lower(), []).append(prod)
                elif isinstance(raw_v, list):
                    for elem in raw_v:
                        if isinstance(elem, str) and len(elem.strip()) >= 2:
                            distinct_str_vals.setdefault(elem.strip().lower(), []).append(prod)

            if len(distinct_str_vals) < 2:
                continue

            matched_val_prods: list[ProductOut] = []
            matched_keys_count = 0
            for sval, sprods in distinct_str_vals.items():
                pat = rf"(?<![a-z0-9]){re.escape(sval)}(?![a-z0-9])"
                if re.search(pat, q_norm) or re.search(pat, orig_low):
                    matched_keys_count += 1
                    for sp in sprods:
                        if sp.product_id not in {x.product_id for x in matched_val_prods}:
                            matched_val_prods.append(sp)

            if matched_keys_count == 1 and 0 < len(matched_val_prods) < len(pool):
                pool = matched_val_prods
                if len(pool) == 1:
                    break

        return pool

    def _hydrate_preserving_rank_order(
        self,
        ordered_ids: list[str],
        already_loaded: dict[str, ProductOut],
    ) -> list[ProductOut]:
        missing = [pid for pid in ordered_ids if pid not in already_loaded]
        if missing:
            for prod in self._product_repo.get_many_by_ids(missing):
                already_loaded[prod.product_id] = prod
        return [already_loaded[pid] for pid in ordered_ids if pid in already_loaded]

    @staticmethod
    def _pick_populated_field(products: list[ProductOut], candidate_fields: list[str]) -> str:
        for cf in candidate_fields:
            if any(extract_authoritative_field(p, cf)[0] for p in products):
                return cf
        return candidate_fields[0]

    @staticmethod
    def _same_fact_val(a: Any, b: Any) -> bool:
        if type(a) is not type(b) and (isinstance(a, bool) or isinstance(b, bool)):
            return False
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b)) <= 1e-6
        if isinstance(a, list) and isinstance(b, list):
            return [str(x).lower() for x in a] == [str(x).lower() for x in b]
        return str(a).strip().lower() == str(b).strip().lower()
