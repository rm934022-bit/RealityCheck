"""PendingClarificationManager persisting options and resolving short variant replies."""

from __future__ import annotations

import re
from typing import Any

from app.conversation.contracts import ClarificationOption, PendingClarification
from app.intelligence.contracts import QueryPlan
from app.retrieval.contracts import ProductConstraints
from app.schemas.api import ProductOut

_SIZE_SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    "extra small": ("xs",),
    "small": ("s",),
    "medium": ("m",),
    "large": ("l",),
    "extra large": ("xl",),
    "double xl": ("xxl", "2xl"),
}

_PRIORITY_DIFF_KEYS: tuple[str, ...] = (
    "colour",
    "capacity_ml",
    "capacity_l",
    "volume_ml",
    "capacity_mah",
    "output_w",
    "wattage_w",
    "pack_of",
    "pieces",
    "thickness_mm",
    "weight_kg",
    "weight_g",
    "sizes",
    "material",
    "bed_size",
    "luggage_size",
)


class ClarificationManager:
    """Constructs targeted clarification options and resolves short customer follow-up answers."""

    def build_pending_clarification(
        self,
        *,
        original_query: str,
        requested_facts: list[str],
        candidates: list[ProductOut],
        clarification_question: str,
        active_constraints: ProductConstraints,
        turn: int,
    ) -> PendingClarification:
        diff_fields = self.find_differentiating_fields(candidates)
        primary_diff = diff_fields[0] if diff_fields else "product_id"
        options: list[ClarificationOption] = []
        seen_vals: dict[str, ClarificationOption] = {}

        for prod in candidates[:10]:
            val = self._get_field_val(prod, primary_diff)
            val_label = self._format_val_label(primary_diff, val, prod)
            key_norm = val_label.lower()
            if key_norm in seen_vals:
                if prod.product_id not in seen_vals[key_norm].matching_product_ids:
                    seen_vals[key_norm].matching_product_ids.append(prod.product_id)
            else:
                opt = ClarificationOption(
                    label=val_label,
                    differentiating_field=primary_diff,
                    differentiating_value=val if not isinstance(val, dict) else str(val),
                    matching_product_ids=[prod.product_id],
                    price_inr=prod.price_inr,
                    stock_status=prod.stock_status.value,
                )
                seen_vals[key_norm] = opt
                options.append(opt)

        return PendingClarification(
            original_query=original_query,
            original_facts_requested=list(dict.fromkeys(requested_facts)),
            candidate_product_ids=[p.product_id for p in candidates[:10]],
            differentiating_fields=diff_fields,
            clarification_question=clarification_question,
            supported_options=options,
            active_constraints=active_constraints.model_copy(deep=True),
            created_at_turn=turn,
        )

    def find_differentiating_fields(self, candidates: list[ProductOut]) -> list[str]:
        if len(candidates) < 2:
            return []
        diffs: list[str] = []

        # Check product_line / brand first if multiple lines or brands matched
        distinct_brands = {p.brand for p in candidates}
        if len(distinct_brands) > 1:
            diffs.append("brand")
        distinct_lines = {p.product_line for p in candidates if p.product_line}
        if len(distinct_lines) > 1:
            diffs.append("product_line")

        for k in _PRIORITY_DIFF_KEYS:
            vals = {self._canonical_repr(p.attributes.get(k)) for p in candidates if k in p.attributes}
            if len(vals) > 1:
                diffs.append(k)

        # Any remaining attribute keys that vary across candidates
        all_attr_keys = sorted({ak for p in candidates for ak in p.attributes})
        for ak in all_attr_keys:
            if ak in diffs:
                continue
            vals = {self._canonical_repr(p.attributes.get(ak)) for p in candidates if ak in p.attributes}
            if len(vals) > 1:
                diffs.append(ak)

        if len({p.price_inr for p in candidates}) > 1 and "price_inr" not in diffs:
            diffs.append("price_inr")
        if len({p.stock_status.value for p in candidates}) > 1 and "stock_status" not in diffs:
            diffs.append("stock_status")
        return diffs

    def resolve_reply(
        self,
        *,
        pending: PendingClarification,
        plan: QueryPlan,
        candidate_products: list[ProductOut],
    ) -> list[str]:
        """Match a short customer reply ('blue', '65W', 'large', 'the cheaper one', 'first one') against pending candidates."""
        if not candidate_products:
            return []

        q_low = plan.normalized_query.lower().strip()
        by_id = {p.product_id: p for p in candidate_products}
        ordered = [by_id[pid] for pid in pending.candidate_product_ids if pid in by_id] or candidate_products

        # 1. Explicit SKU in reply
        for ent in plan.resolved_entities:
            if ent.entity_type == "product_id" and ent.canonical_value in by_id:
                return [ent.canonical_value]

        # 2. Ordinal reference ('first one', 'second one', 'last one')
        for ref in plan.context_references:
            if ref.reference_type == "ordinal_selection" and ref.ordinal_index is not None:
                idx = ref.ordinal_index
                if idx == -1 and ordered:
                    return [ordered[-1].product_id]
                if 0 <= idx < len(ordered):
                    return [ordered[idx].product_id]

        # 3. Relative price reference ('the cheaper one', 'the costlier one', 'sasta wala')
        if re.search(r"\b(?:cheaper|cheapest|lowest\s+price|sast[aei])\b", q_low):
            min_p = min(p.price_inr for p in ordered)
            return [p.product_id for p in ordered if p.price_inr == min_p]
        if re.search(r"\b(?:costlier|most\s+expensive|meh(?:e)?ng[aei])\b", q_low):
            max_p = max(p.price_inr for p in ordered)
            return [p.product_id for p in ordered if p.price_inr == max_p]

        # 4. Filter ordered candidates using newly specified brand, product_line, colour, material, numeric units, or size words
        matched = list(ordered)

        req_brands = [e.canonical_value.lower() for e in plan.resolved_entities if e.entity_type == "brand"]
        if req_brands:
            sub = [p for p in matched if p.brand.lower() in req_brands]
            if sub:
                matched = sub

        req_lines = [e.canonical_value.lower() for e in plan.resolved_entities if e.entity_type == "product_line"]
        if req_lines:
            sub = [p for p in matched if (p.product_line or "").lower() in req_lines]
            if sub:
                matched = sub

        req_cols = [e.canonical_value.lower() for e in plan.resolved_entities if e.entity_type == "colour"]
        if req_cols:
            sub = [p for p in matched if str(p.attributes.get("colour", "")).lower() in req_cols]
            if sub:
                matched = sub

        req_mats = [e.canonical_value.lower() for e in plan.resolved_entities if e.entity_type == "material"]
        if req_mats:
            sub = [
                p
                for p in matched
                if any(
                    str(p.attributes.get(mk, "")).lower() in req_mats
                    for mk in ("material", "upper_material", "sole_material", "blade_material")
                )
            ]
            if sub:
                matched = sub

        # Numeric unit / attribute matches ('65W', '500 ml', 'pack of 6', '10 mm')
        for ne in plan.numeric_expressions:
            target_val = ne.converted_value if ne.converted_value is not None else ne.value
            if ne.mapped_field and ne.mapped_field != "price_inr":
                sub = [
                    p
                    for p in matched
                    if ne.mapped_field in p.attributes
                    and isinstance(p.attributes[ne.mapped_field], (int, float))
                    and not isinstance(p.attributes[ne.mapped_field], bool)
                    and abs(float(p.attributes[ne.mapped_field]) - float(target_val)) < 1e-6
                ]
                if sub:
                    matched = sub
            elif ne.mapped_field == "price_inr" and ne.operator == "eq":
                sub = [p for p in matched if p.price_inr == int(round(ne.value))]
                if sub:
                    matched = sub

        # Size token matching ('large' -> 'L', 'XL', 'UK 8', 'king', 'cabin')
        expanded_size_tokens: set[str] = set()
        for phrase, codes in _SIZE_SYNONYM_MAP.items():
            if re.search(rf"\b{re.escape(phrase)}\b", q_low):
                expanded_size_tokens.update(codes)
        for tok in q_low.split():
            if tok.upper() in {"XS", "S", "M", "L", "XL", "XXL"}:
                expanded_size_tokens.add(tok.lower())
        uk_m = re.search(r"\buk\s*(\d{1,2})\b", q_low)
        if uk_m:
            expanded_size_tokens.add(f"uk {uk_m.group(1)}")

        if expanded_size_tokens:
            sub = []
            for p in matched:
                p_sizes = p.attributes.get("sizes")
                if isinstance(p_sizes, list) and any(str(s).lower() in expanded_size_tokens for s in p_sizes):
                    sub.append(p)
                elif str(p.attributes.get("bed_size", "")).lower() in expanded_size_tokens:
                    sub.append(p)
                elif str(p.attributes.get("luggage_size", "")).lower() in expanded_size_tokens:
                    sub.append(p)
            if sub:
                matched = sub

        # Direct option label match against pending.supported_options
        if len(matched) == len(ordered):
            for opt in pending.supported_options:
                lbl = opt.label.lower()
                if lbl and re.search(rf"\b{re.escape(lbl)}\b", q_low):
                    return list(opt.matching_product_ids)

        if len(matched) < len(ordered):
            return [p.product_id for p in matched]
        return []

    @staticmethod
    def _get_field_val(prod: ProductOut, field: str) -> Any:
        if field == "brand":
            return prod.brand
        if field == "product_line":
            return prod.product_line or prod.title
        if field == "price_inr":
            return prod.price_inr
        if field == "stock_status":
            return prod.stock_status.value
        if field == "product_id":
            return prod.product_id
        return prod.attributes.get(field)

    @staticmethod
    def _format_val_label(field: str, val: Any, prod: ProductOut) -> str:
        if val is None:
            return prod.title
        if isinstance(val, list):
            return ", ".join(str(x) for x in val)
        if field.endswith("_ml"):
            return f"{val} ml"
        if field.endswith("_l"):
            return f"{val} L"
        if field.endswith("_w"):
            return f"{val} W"
        if field.endswith("_mm"):
            return f"{val} mm"
        if field.endswith("_cm"):
            return f"{val} cm"
        if field.endswith("_kg"):
            return f"{val} kg"
        if field.endswith("_g"):
            return f"{val} g"
        if field == "pack_of":
            return f"pack of {val}"
        return str(val)

    @staticmethod
    def _canonical_repr(val: Any) -> str:
        if isinstance(val, list):
            return "|".join(str(x).lower() for x in val)
        return str(val).lower()
