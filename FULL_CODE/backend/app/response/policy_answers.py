"""Grounded store policy and product-dependent policy answer composer."""

from __future__ import annotations

from app.decision.contracts import DecisionResult
from app.decision.variant_fact_agreement import extract_authoritative_field


class PolicyAnswerComposer:
    """Composes exact policy answers preserving official conditions, exceptions, and section citations."""

    def compose(self, *, decision: DecisionResult) -> str:
        sections = decision.selected_policies
        prods = decision.selected_products

        if not sections:
            return "Our official store policy document does not specify rules for that request."

        parts: list[str] = []
        for sec in sections:
            parts.append(f"According to Policy Section {sec.section_id} ({sec.title}): {sec.body_text.strip()}")

        if prods:
            lead = prods[0]
            if decision.requires_warranty_policy_3_1_explanation:
                parts.append(
                    f"For {lead.title} ({lead.product_id}, ₹{lead.price_inr}), no `warranty_months` is listed in "
                    "the catalogue, so it carries no brand warranty under Section 3.1 (the 30-day return policy applies)."
                )
            else:
                pres, wval = extract_authoritative_field(lead, "warranty_months")
                if pres and any(s.section_id.startswith("3.") for s in sections):
                    parts.append(
                        f"In the catalogue, {lead.title} ({lead.product_id}, ₹{lead.price_inr}) lists a brand warranty of {wval} months."
                    )
                else:
                    delivery_note = ""
                    if any(s.section_id == "2.1" for s in sections):
                        delivery_note = (
                            f" At ₹{lead.price_inr}, shipping is free (≥ ₹499)."
                            if lead.price_inr >= 499
                            else f" At ₹{lead.price_inr} (below ₹499), a ₹49 delivery charge applies."
                        )
                    parts.append(
                        f"Referenced product: {lead.title} ({lead.product_id}, ₹{lead.price_inr}, "
                        f"stock: {lead.stock_status.value}, category: {lead.sub_category}).{delivery_note}"
                    )

        return " ".join(parts)
