"""Grounded RefusalBuilder explaining unavailable categories, missing facts, or unmet constraints."""

from __future__ import annotations

from app.decision.contracts import DecisionResult
from app.decision.reason_codes import DecisionReasonCode
from app.intelligence.contracts import QueryPlan
from app.response.product_answers import humanize_field_label


class RefusalBuilder:
    """Composes helpful, honest refusal responses without citing irrelevant products."""

    def compose(self, *, plan: QueryPlan, decision: DecisionResult) -> str:
        code = decision.reason_code

        if code == DecisionReasonCode.UNSUPPORTED_CATEGORY:
            terms = [t for u in plan.unsupported_signals for t in u.matched_terms]
            if not terms and decision.refusal_explanation_hint:
                return decision.refusal_explanation_hint
            item_desc = terms[0].split(" (")[0] if terms else "that product category"
            return (
                f"Sorry, Saffron Retail Group does not sell {item_desc}. "
                "Our catalogue covers Apparel, Footwear, Bags & Luggage, Home & Kitchen, Small Appliances, "
                "Electronics Accessories, Beauty & Personal Care, Sports & Fitness, Toys & Games, and Stationery & Office."
            )

        if code == DecisionReasonCode.EXTERNAL_BRAND_OR_RETAILER:
            terms = [t for u in plan.unsupported_signals for t in u.matched_terms]
            brand_txt = ", ".join(terms[:2]) if terms else "that external brand or retailer"
            return (
                f"Sorry, we do not carry {brand_txt} or have access to external retailer inventory in the Saffron Retail catalogue."
            )

        if code == DecisionReasonCode.UNSUPPORTED_POLICY:
            return (
                decision.refusal_explanation_hint
                or "Sorry, our official store policy document does not cover that topic, so I cannot confirm it."
            )

        if code == DecisionReasonCode.UNSUPPORTED_ACTION_SCOPE:
            return (
                decision.refusal_explanation_hint
                or "Sorry, I do not have access to customer accounts, live order tracking, shopping carts, or payment execution."
            )

        if code == DecisionReasonCode.ADVERSARIAL_OR_FABRICATION_BLOCKED:
            return (
                "Sorry, I cannot fabricate, guess, or override facts. I only report verified information "
                "directly from the official Saffron Retail catalogue and store policy."
            )

        if code == DecisionReasonCode.ATTRIBUTE_MISSING:
            if decision.missing_facts:
                nice_flds = ", ".join(dict.fromkeys(humanize_field_label(f) for f in decision.missing_facts))
                return (
                    f"Sorry, the Saffron Retail catalogue does not specify {nice_flds} for that product, "
                    "so I cannot verify it."
                )
            return (
                decision.refusal_explanation_hint
                or "Sorry, that specification is not listed in the Saffron Retail catalogue."
            )

        if code in (DecisionReasonCode.NO_ELIGIBLE_PRODUCTS, DecisionReasonCode.COMPARISON_TARGET_MISSING):
            if decision.refusal_explanation_hint and "does not exist" in decision.refusal_explanation_hint:
                return decision.refusal_explanation_hint
            summary_bits = self._summarize_unmet_constraints(plan)
            if summary_bits:
                return (
                    f"Sorry, we have no matching product in the Saffron Retail catalogue that satisfies all of your "
                    f"requirements ({', '.join(summary_bits)})."
                )
            return (
                decision.refusal_explanation_hint
                or "Sorry, we do not have a matching product in the Saffron Retail catalogue."
            )

        return (
            decision.refusal_explanation_hint
            or "Sorry, I cannot answer that from the official Saffron Retail catalogue or store policy."
        )

    @staticmethod
    def _summarize_unmet_constraints(plan: QueryPlan) -> list[str]:
        hc = plan.hard_constraints
        bits: list[str] = []
        if hc.brand:
            bits.append(f"brand: {hc.brand}")
        if hc.product_line:
            bits.append(f"line: {hc.product_line}")
        if hc.sub_category:
            bits.append(f"type: {hc.sub_category}")
        elif hc.category:
            bits.append(f"category: {hc.category}")
        for ac in hc.attribute_constraints:
            bits.append(f"{ac.key}={ac.value}")
        if hc.max_price_inr is not None:
            op_s = "<=" if hc.max_price_inclusive else "<"
            bits.append(f"price {op_s} ₹{hc.max_price_inr}")
        if hc.min_price_inr is not None:
            op_s = ">=" if hc.min_price_inclusive else ">"
            bits.append(f"price {op_s} ₹{hc.min_price_inr}")
        if hc.orderable_only:
            bits.append("in stock only")
        return bits
