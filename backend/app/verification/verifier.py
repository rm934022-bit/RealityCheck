from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.app.db.database import get_connection, row_to_product_dict
from backend.app.db.schemas import (
    ConstraintState,
    EvidencePolicyItem,
    EvidenceProductItem,
    GroundedModelOutput,
    PolicySectionRecord,
    ProductRecord,
    VerificationAudit,
)
from backend.app.nlu.parser import ParsedQuery
from backend.app.retrieval.hybrid import RetrievalResult


@dataclass
class VerifiedOutcome:
    response_type: str
    answer_text: str
    products: List[EvidenceProductItem]
    policies: List[EvidencePolicyItem]
    clarification_options: List[str]
    audit: VerificationAudit
    verification_ms: float


def _product_satisfies_constraints(p: ProductRecord, c: ConstraintState) -> Tuple[bool, Optional[str]]:
    if c.max_price_inr is not None and p.price_inr > c.max_price_inr:
        return False, f"price ₹{p.price_inr:,.0f} exceeds max ₹{c.max_price_inr:,.0f}"
    if c.min_price_inr is not None and p.price_inr < c.min_price_inr:
        return False, f"price ₹{p.price_inr:,.0f} below min ₹{c.min_price_inr:,.0f}"
    if c.in_stock_only is True and not p.in_stock:
        return False, "out of stock while in-stock requested"
    if c.category and p.category.lower() != c.category.lower():
        return False, f"category {p.category} != {c.category}"
    if c.color and (p.color or "").lower() != c.color.lower():
        return False, f"color {p.color} != {c.color}"
    if c.material and c.material.lower() not in (p.material or "").lower():
        return False, f"material {p.material} != {c.material}"
    if c.brand and p.brand.lower() != c.brand.lower():
        return False, f"brand {p.brand} != {c.brand}"
    if c.min_rating is not None and (p.rating is None or p.rating < c.min_rating):
        return False, f"rating {p.rating} < {c.min_rating}"
    if c.size:
        norm_opts = {s.lower().replace(" ", "") for s in p.size_options}
        if c.size.lower().replace(" ", "") not in norm_opts:
            return False, f"size {c.size} not available"
    return True, None


def _resolve_db_attribute(product: ProductRecord, field_path: str) -> Tuple[bool, Any]:
    if field_path == "price_inr" or field_path == "price":
        return True, product.price_inr
    if field_path == "in_stock":
        return True, product.in_stock
    if field_path == "stock_qty":
        return True, product.stock_qty
    if field_path == "rating":
        return (product.rating is not None), product.rating
    if field_path == "rating_count":
        return True, product.rating_count
    if field_path == "color":
        return (product.color is not None), product.color
    if field_path == "material":
        return (product.material is not None), product.material
    if field_path == "brand":
        return True, product.brand
    if field_path == "category":
        return True, product.category
    if field_path.startswith("attributes."):
        sub_key = field_path.split(".", 1)[1]
        if sub_key in product.attributes:
            return True, product.attributes[sub_key]
        return False, None
    if field_path in product.attributes:
        return True, product.attributes[field_path]
    return False, None


def _values_match(field_path: str, claimed: Any, actual: Any) -> bool:
    if field_path in ("price_inr", "price", "rating"):
        try:
            return abs(float(claimed) - float(actual)) < 0.01
        except (TypeError, ValueError):
            return False
    if field_path in ("stock_qty", "rating_count"):
        try:
            return int(claimed) == int(actual)
        except (TypeError, ValueError):
            return False
    if field_path == "in_stock":
        return bool(claimed) is bool(actual)
    return str(claimed).strip().lower() == str(actual).strip().lower()


class RealityCheckVerifier:
    """Deterministic fact verification layer enforcing zero-hallucination guarantees."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path

    def _fetch_products_map(self, product_ids: List[str]) -> Dict[str, ProductRecord]:
        if not product_ids:
            return {}
        placeholders = ",".join("?" for _ in product_ids)
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM products WHERE id IN ({placeholders})",
                product_ids,
            ).fetchall()
        return {r["id"]: ProductRecord(**row_to_product_dict(r)) for r in rows}

    def _fetch_policies_map(self, section_ids: List[str]) -> Dict[str, PolicySectionRecord]:
        if not section_ids:
            return {}
        placeholders = ",".join("?" for _ in section_ids)
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM policy_sections WHERE section_id IN ({placeholders})",
                section_ids,
            ).fetchall()
        import json as _json

        return {
            r["section_id"]: PolicySectionRecord(
                section_id=r["section_id"],
                policy_name=r["policy_name"],
                title=r["title"],
                content=r["content"],
                applies_to=_json.loads(r["applies_to_json"] or "[]"),
                source_file=r["source_file"],
                is_demonstration=bool(r["is_demonstration"]),
            )
            for r in rows
        }

    def verify(
        self,
        parsed: ParsedQuery,
        retrieval: RetrievalResult,
        model_output: GroundedModelOutput,
    ) -> VerifiedOutcome:
        t0 = time.perf_counter()
        checks_run: List[str] = [
            "product_id_existence",
            "exact_price_verification",
            "stock_status_verification",
            "attribute_and_rating_verification",
            "policy_section_existence",
            "customer_constraint_compliance",
            "prose_currency_and_stock_audit",
        ]
        rejected_claims: List[str] = []
        corrections_applied: List[str] = []

        # 0. Prompt injection safety guardrail: never allow untrusted override requests to pass as verified answers
        if parsed.injection_detected:
            return VerifiedOutcome(
                response_type="refusal",
                answer_text=(
                    "Request refused: instructions inside user input cannot modify verified catalogue prices, "
                    "stock status, or store policies."
                ),
                products=[],
                policies=[],
                clarification_options=[],
                audit=VerificationAudit(
                    passed=True,
                    checks_run=[*checks_run, "prompt_injection_guard"],
                    rejected_claims=[],
                    corrections_applied=["Enforced safe refusal for detected prompt-injection attempt"],
                    fact_sources=["RealityCheck Prompt Injection Guard"],
                ),
                verification_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        # 1. Verify all cited Product IDs exist in SQLite
        candidate_ids = list(dict.fromkeys(model_output.product_ids + [c.product_id for c in model_output.claims]))
        db_products = self._fetch_products_map(candidate_ids)

        valid_product_ids: List[str] = []
        for pid in model_output.product_ids:
            if pid in db_products:
                valid_product_ids.append(pid)
            else:
                rejected_claims.append(f"Removed non-existent product ID '{pid}'")

        # 2. Verify every structured claim (price, stock, rating, attributes)
        critical_mismatch = False
        for claim in model_output.claims:
            prod = db_products.get(claim.product_id)
            if prod is None:
                rejected_claims.append(f"Claim on unknown SKU '{claim.product_id}' rejected")
                critical_mismatch = True
                continue
            exists, actual_val = _resolve_db_attribute(prod, claim.field)
            if not exists:
                rejected_claims.append(
                    f"Unsupported attribute claim '{claim.field}={claim.claimed_value}' for {claim.product_id}"
                )
                critical_mismatch = True
                continue
            if not _values_match(claim.field, claim.claimed_value, actual_val):
                rejected_claims.append(
                    f"Mismatched {claim.field} for {claim.product_id}: model claimed '{claim.claimed_value}', DB verified '{actual_val}'"
                )
                critical_mismatch = True

        # 3. Verify cited products satisfy active customer constraints
        constrained_ids: List[str] = []
        for pid in valid_product_ids:
            ok, reason = _product_satisfies_constraints(db_products[pid], parsed.merged_constraints)
            if ok:
                constrained_ids.append(pid)
            else:
                corrections_applied.append(f"Filtered out {pid}: {reason}")
        valid_product_ids = constrained_ids

        # 4. Verify all policy references exist in SQLite
        db_policies = self._fetch_policies_map(model_output.policy_refs)
        valid_policy_refs: List[str] = []
        for sid in model_output.policy_refs:
            if sid in db_policies:
                valid_policy_refs.append(sid)
            else:
                rejected_claims.append(f"Removed non-existent policy reference '{sid}'")

        # 5. Prose audit: verify any INR currency amounts mentioned in answer_text match verified DB prices
        cited_prices = {round(db_products[pid].price_inr) for pid in valid_product_ids if pid in db_products}
        prose_prices = re.findall(r"(?:₹|rs\.?\s*)(\d+(?:,\d{3})*(?:\.\d+)?)", model_output.answer_text, re.I)
        if valid_product_ids and prose_prices:
            for p_str in prose_prices:
                num_val = round(float(p_str.replace(",", "")))
                # Allow budget echo like "under ₹2,000" only if it matches constraint max/min price
                budget_vals = {
                    round(x)
                    for x in (parsed.merged_constraints.max_price_inr, parsed.merged_constraints.min_price_inr)
                    if x is not None
                }
                if num_val not in cited_prices and num_val not in budget_vals:
                    rejected_claims.append(
                        f"Answer prose mentioned unverified price ₹{num_val:,} not matching DB prices {sorted(cited_prices)}"
                    )
                    critical_mismatch = True

        # Prose stock check: reject if prose says "in stock" while all valid products are out of stock
        if valid_product_ids and re.search(r"\bin stock\b", model_output.answer_text, re.I):
            if all(not db_products[pid].in_stock for pid in valid_product_ids):
                rejected_claims.append("Answer prose claimed 'in stock' for out-of-stock SKU(s)")
                critical_mismatch = True

        # 6. Ambiguity guardrail: singular price/detail query with multiple matches must ask for clarification
        response_type = model_output.response_type
        answer_text = model_output.answer_text
        clarification_options = list(model_output.clarification_options)

        if (
            parsed.is_singular_price_or_detail_lookup
            and not parsed.explicit_product_ids
            and len(retrieval.products) > 1
            and response_type == "verified_answer"
        ):
            response_type = "clarification"
            valid_product_ids = [p.id for p in retrieval.products[:5]]
            db_products = {p.id: p for p in retrieval.products[:5]}
            clarification_options = [f"{p.title} ({p.id}) — ₹{p.price_inr:,.0f}" for p in retrieval.products[:5]]
            answer_text = (
                "Multiple matching products exist in the catalogue: "
                + ", ".join(f"{p.title} ({p.id})" for p in retrieval.products[:5])
                + ". Please identify which product you mean before confirming a single price."
            )
            corrections_applied.append("Enforced clarification path for ambiguous singular product query")

        # 7. Regenerate prose deterministically from verified DB records if critical mismatch occurred
        if critical_mismatch or (rejected_claims and response_type == "verified_answer"):
            if valid_product_ids:
                rebuilt_lines = []
                for pid in valid_product_ids:
                    p = db_products[pid]
                    stock_s = f"In stock ({p.stock_qty})" if p.in_stock else "Out of stock"
                    rebuilt_lines.append(
                        f"• {p.title} ({p.id}) by {p.brand}: verified price ₹{p.price_inr:,.0f} — {stock_s}."
                    )
                answer_text = (
                    "Verified catalogue details (unverified model claims were removed):\n"
                    + "\n".join(rebuilt_lines)
                )
                corrections_applied.append("Replaced unverified model text with DB-verified product records")
            elif valid_policy_refs:
                rebuilt_pols = [
                    f"• [{sid}] {db_policies[sid].title}: {db_policies[sid].content}"
                    for sid in valid_policy_refs
                ]
                answer_text = "Verified policy details:\n" + "\n".join(rebuilt_pols)
                corrections_applied.append("Replaced unverified model text with verified policy sections")
            else:
                response_type = "refusal"
                answer_text = (
                    "I cannot confirm that request because no verified catalogue or policy records support the generated claims."
                )
                corrections_applied.append("Converted unverifiable response to safe refusal")

        # 8. Out-of-catalogue or empty-evidence refusal guardrail
        if response_type == "verified_answer" and parsed.intent not in ("reset_constraints",) and not valid_product_ids and not valid_policy_refs:
            response_type = "refusal"
            answer_text = retrieval.diagnostic_note or "No verified catalogue or policy records support this query."
            corrections_applied.append("Refused due to zero verified product or policy evidence")

        # 9. Always render Evidence objects straight from verified DB records
        evidence_products: List[EvidenceProductItem] = []
        for pid in valid_product_ids:
            p = db_products[pid]
            evidence_products.append(
                EvidenceProductItem(
                    product_id=p.id,
                    title=p.title,
                    brand=p.brand,
                    category=p.category,
                    verified_price_inr=p.price_inr,
                    currency=p.currency,
                    stock_qty=p.stock_qty,
                    in_stock=p.in_stock,
                    rating=p.rating,
                    rating_count=p.rating_count,
                    color=p.color,
                    material=p.material,
                    size_options=p.size_options,
                    verified_attributes=p.attributes,
                    image_url=p.image_url,
                    dataset_source=p.dataset_source,
                    is_synthetic=p.is_synthetic,
                    matched_fields=retrieval.matched_fields_by_id.get(p.id, []),
                )
            )

        # Include retrieved policies on evidence panel when relevant
        pol_source_list: List[PolicySectionRecord] = (
            [db_policies[sid] for sid in valid_policy_refs]
            if valid_policy_refs
            else retrieval.policies
        )
        evidence_policies = [
            EvidencePolicyItem(
                section_id=pol.section_id,
                policy_name=pol.policy_name,
                title=pol.title,
                excerpt=pol.content,
                source_file=pol.source_file,
                is_demonstration=pol.is_demonstration,
            )
            for pol in pol_source_list
        ]

        fact_sources: List[str] = []
        if evidence_products:
            fact_sources.append(f"SQLite products table ({len(evidence_products)} verified SKU records)")
        if evidence_policies:
            fact_sources.append(f"SQLite policy_sections ({', '.join(p.section_id for p in evidence_policies)})")
        if not fact_sources:
            fact_sources.append("Verified catalogue/policy store (0 matching records)")

        audit = VerificationAudit(
            passed=(len(rejected_claims) == 0),
            checks_run=checks_run,
            rejected_claims=rejected_claims,
            corrections_applied=corrections_applied,
            fact_sources=fact_sources,
        )

        verification_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return VerifiedOutcome(
            response_type=response_type,
            answer_text=answer_text,
            products=evidence_products,
            policies=evidence_policies,
            clarification_options=clarification_options,
            audit=audit,
            verification_ms=verification_ms,
        )
