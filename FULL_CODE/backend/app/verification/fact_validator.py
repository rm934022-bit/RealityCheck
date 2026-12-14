"""FactValidator verifying stated_facts against cited catalogue records and missing-value semantics."""

from __future__ import annotations

from app.decision.variant_fact_agreement import extract_authoritative_field
from app.schemas.api import ProductOut
from app.schemas.submission import StatedFact


class FactValidator:
    """Verifies that every StatedFact is about a cited SKU, exists on that SKU, and matches its exact value."""

    def validate_and_repair(
        self,
        *,
        cited_products_by_id: dict[str, ProductOut],
        cited_product_ids: list[str],
        stated_facts: list[StatedFact],
    ) -> tuple[list[StatedFact], list[str]]:
        adjustments: list[str] = []
        cited_set = set(cited_product_ids)
        clean_facts: list[StatedFact] = []
        seen: set[tuple[str, str]] = set()

        for sf in stated_facts:
            if sf.product_id not in cited_set or sf.product_id not in cited_products_by_id:
                adjustments.append(f"Removed stated_fact on un-cited product {sf.product_id}.")
                continue
            if (sf.product_id, sf.field) in seen:
                continue
            prod = cited_products_by_id[sf.product_id]
            is_pres, auth_val = extract_authoritative_field(prod, sf.field)
            if not is_pres or auth_val is None or isinstance(auth_val, dict):
                adjustments.append(
                    f"Removed unsupported stated_fact {sf.product_id}.{sf.field} (absent in catalogue)."
                )
                continue
            seen.add((sf.product_id, sf.field))
            if sf.value != auth_val:
                adjustments.append(
                    f"Aligned stated_fact {sf.product_id}.{sf.field} from {sf.value!r} to authoritative {auth_val!r}."
                )
            clean_facts.append(StatedFact(product_id=sf.product_id, field=sf.field, value=auth_val))

        return clean_facts, adjustments
