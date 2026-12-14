"""Grounded deterministic product lookup, attribute, search, and superlative answer composer."""

from __future__ import annotations

from typing import Any

from app.decision.contracts import DecisionResult
from app.decision.reason_codes import DecisionReasonCode
from app.decision.variant_fact_agreement import extract_authoritative_field
from app.intelligence.contracts import QueryPlan
from app.schemas.api import ProductOut


def humanize_stock(stock_val: str) -> str:
    if stock_val == "in_stock":
        return "in stock"
    if stock_val == "low_stock":
        return "low stock (orderable)"
    if stock_val == "out_of_stock":
        return "out of stock (cannot be ordered)"
    return stock_val


def format_field_value(field: str, value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if field == "price_inr" or field == "mrp_inr" or field == "discount_inr":
        return f"₹{int(value)}"
    if field == "stock_status":
        return humanize_stock(str(value))
    if field.endswith("_months"):
        return f"{value} months"
    if field.endswith("_mm"):
        return f"{value} mm"
    if field.endswith("_cm"):
        return f"{value} cm"
    if field.endswith("_m"):
        return f"{value} m"
    if field.endswith("_in"):
        return f"{value} inches"
    if field.endswith("_l"):
        return f"{value} L"
    if field.endswith("_ml"):
        return f"{value} ml"
    if field.endswith("_mah"):
        return f"{value} mAh"
    if field.endswith("_w"):
        return f"{value} W"
    if field.endswith("_kg"):
        return f"{value} kg"
    if field.endswith("_g"):
        return f"{value} g"
    if field.endswith("_hours"):
        return f"{value} hours"
    if field.endswith("_min"):
        return f"{value} min"
    if field.endswith("_c"):
        return f"{value} °C"
    return str(value)


def humanize_field_label(field: str) -> str:
    labels = {
        "price_inr": "selling price",
        "mrp_inr": "MRP",
        "discount_inr": "discount",
        "stock_status": "stock status",
        "warranty_months": "brand warranty",
        "thickness_mm": "thickness",
        "capacity_l": "capacity",
        "capacity_ml": "capacity",
        "volume_ml": "volume",
        "capacity_mah": "battery capacity",
        "output_w": "power output",
        "wattage_w": "wattage",
        "weight_g": "weight",
        "weight_kg": "weight",
        "runtime_min": "runtime",
        "battery_life_hours": "battery life",
        "max_temp_c": "maximum temperature",
        "fits_laptop_upto_in": "fits laptop up to",
        "pack_of": "pack size",
    }
    return labels.get(field, field.replace("_", " "))


class ProductAnswerComposer:
    """Composes concise, evidence-grounded product answers strictly from cited ProductOut records."""

    def compose(self, *, plan: QueryPlan, decision: DecisionResult) -> str:
        prods = decision.selected_products
        if not prods:
            return "No matching products were found in the Saffron Retail catalogue."

        if decision.reason_code == DecisionReasonCode.SUPERLATIVE_RESOLVED and plan.superlative is not None:
            return self._compose_superlative(plan=plan, decision=decision, prods=prods)

        if decision.reason_code == DecisionReasonCode.FILTERED_SEARCH_MATCH:
            return self._compose_filtered_list(plan=plan, prods=prods)

        if decision.requires_warranty_policy_3_1_explanation:
            return self._compose_missing_warranty_policy_3_1(prods=prods)

        if len(prods) == 1:
            return self._compose_single_product(plan=plan, decision=decision, prod=prods[0])

        return self._compose_variants_agree(plan=plan, decision=decision, prods=prods)

    def _compose_single_product(
        self,
        *,
        plan: QueryPlan,
        decision: DecisionResult,
        prod: ProductOut,
    ) -> str:
        req_map = {rf.field: rf for rf in plan.requested_facts}
        clauses: list[str] = []

        # Check if there is a polar value verification question ("Is this shirt cotton?", "Is it dishwasher safe?")
        for fld in decision.facts_requested:
            if fld == "price_inr":
                clauses.append(f"selling price ₹{prod.price_inr}")
                continue
            if fld == "mrp_inr":
                clauses.append(f"MRP ₹{prod.mrp_inr}")
                continue
            if fld == "discount_inr":
                clauses.append(f"discount ₹{prod.discount_inr} (MRP ₹{prod.mrp_inr}, selling price ₹{prod.price_inr})")
                continue
            if fld == "stock_status":
                clauses.append(f"status: {humanize_stock(prod.stock_status.value)}")
                continue

            is_pres, val = extract_authoritative_field(prod, fld)
            if not is_pres:
                continue
            rf = req_map.get(fld)
            lbl = humanize_field_label(fld)
            if rf and rf.is_verification_question and rf.expected_value_check is not None:
                matches_exp = self._matches_expected(val, rf.expected_value_check)
                verdict = "Yes" if matches_exp else "No"
                clauses.append(f"{verdict} ({lbl}: {format_field_value(fld, val)})")
            elif isinstance(val, bool):
                verdict = "Yes" if val else "No"
                clauses.append(f"{lbl}: {verdict}")
            else:
                clauses.append(f"{lbl}: {format_field_value(fld, val)}")

        # Always include authoritative selling price & stock status context cleanly
        if not any("selling price" in c for c in clauses):
            clauses.append(f"selling price ₹{prod.price_inr}")
        if not any("status:" in c for c in clauses):
            clauses.append(f"status: {humanize_stock(prod.stock_status.value)}")

        return f"{prod.title} ({prod.product_id}) — " + "; ".join(clauses) + "."

    def _compose_variants_agree(
        self,
        *,
        plan: QueryPlan,
        decision: DecisionResult,
        prods: list[ProductOut],
    ) -> str:
        lead = prods[0]
        sku_list = ", ".join(p.product_id for p in prods)
        shared_parts: list[str] = []
        for fld in decision.facts_requested:
            is_pres, val = extract_authoritative_field(lead, fld)
            if is_pres:
                shared_parts.append(f"{humanize_field_label(fld)}: {format_field_value(fld, val)}")
        if not shared_parts:
            shared_parts.append(f"selling price: ₹{lead.price_inr}")

        _ = plan
        return (
            f"All matching variants ({sku_list}; e.g. {lead.title}) share the same "
            + ", ".join(shared_parts)
            + "."
        )

    def _compose_missing_warranty_policy_3_1(self, *, prods: list[ProductOut]) -> str:
        if len(prods) == 1:
            p = prods[0]
            return (
                f"{p.title} ({p.product_id}, ₹{p.price_inr}) does not list a warranty period "
                "(`warranty_months`), so per Policy Section 3.1 it carries no brand warranty "
                "(it is still covered by the 30-day return policy under Section 1.1)."
            )
        skus = ", ".join(p.product_id for p in prods)
        return (
            f"The matching products ({skus}; e.g. {prods[0].title}, ₹{prods[0].price_inr}) do not list a "
            "`warranty_months` period, so under Policy Section 3.1 they carry no brand warranty "
            "(the 30-day return policy still applies)."
        )

    def _compose_filtered_list(self, *, plan: QueryPlan, prods: list[ProductOut]) -> str:
        lines = []
        for p in prods:
            extras: list[str] = []
            for ac in plan.hard_constraints.attribute_constraints:
                pres, aval = extract_authoritative_field(p, ac.key)
                if pres:
                    extras.append(f"{humanize_field_label(ac.key)}: {format_field_value(ac.key, aval)}")
            extra_str = f", {', '.join(extras)}" if extras else ""
            lines.append(
                f"- {p.title} ({p.product_id}): ₹{p.price_inr}, {humanize_stock(p.stock_status.value)}{extra_str}"
            )
        header = f"Here are {len(prods)} matching option(s) from our catalogue:"
        return header + "\n" + "\n".join(lines)

    def _compose_superlative(
        self,
        *,
        plan: QueryPlan,
        decision: DecisionResult,
        prods: list[ProductOut],
    ) -> str:
        assert plan.superlative is not None
        winner = prods[0]
        kind_labels = {
            "cheapest": "cheapest",
            "most_expensive": "most expensive",
            "highest_rated": "highest-rated",
            "highest_discount": "highest-discount",
            "largest_attribute": f"highest {humanize_field_label(plan.superlative.attribute_key or '')}",
            "smallest_attribute": f"lowest {humanize_field_label(plan.superlative.attribute_key or '')}",
        }
        k_lbl = kind_labels.get(plan.superlative.kind, plan.superlative.kind)

        metric_bits = [f"₹{winner.price_inr}", humanize_stock(winner.stock_status.value)]
        if plan.superlative.kind == "highest_rated" and winner.rating is not None:
            metric_bits.append(f"rating {winner.rating} ({winner.review_count} reviews)")
        elif plan.superlative.kind == "highest_discount":
            metric_bits.append(f"discount ₹{winner.discount_inr} off MRP ₹{winner.mrp_inr}")
        elif plan.superlative.attribute_key:
            pres, aval = extract_authoritative_field(winner, plan.superlative.attribute_key)
            if pres:
                metric_bits.append(
                    f"{humanize_field_label(plan.superlative.attribute_key)} {format_field_value(plan.superlative.attribute_key, aval)}"
                )

        if len(decision.superlative_tie_ids) > 1 and len(prods) > 1:
            tied_parts = [f"{p.title} ({p.product_id}, ₹{p.price_inr})" for p in prods]
            return f"There is a tie for the {k_lbl} matching option: " + "; ".join(tied_parts) + f" ({', '.join(metric_bits[1:])})."

        return f"The {k_lbl} matching option is {winner.title} ({winner.product_id}) — {', '.join(metric_bits)}."

    @staticmethod
    def _matches_expected(actual: Any, expected: Any) -> bool:
        if isinstance(actual, bool) and isinstance(expected, bool):
            return actual is expected
        if isinstance(actual, list):
            return any(str(x).strip().lower() == str(expected).strip().lower() for x in actual)
        return str(actual).strip().lower() == str(expected).strip().lower()
