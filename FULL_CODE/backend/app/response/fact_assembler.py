"""FactAssembler building authoritative stated_prices and stated_facts with preserved types."""

from __future__ import annotations

from app.decision.contracts import DecisionResult
from app.decision.variant_fact_agreement import extract_authoritative_field
from app.schemas.api import ProductOut
from app.schemas.submission import FinalAction, StatedFact, StatedPrice


class FactAssembler:
    """Populates stated_prices and stated_facts strictly from cited authoritative ProductOut records."""

    def assemble(
        self,
        *,
        decision: DecisionResult,
        cited_product_ids: list[str],
        include_prices_for_cited: bool = True,
    ) -> tuple[list[StatedPrice], list[StatedFact]]:
        if decision.action == FinalAction.REFUSE or not cited_product_ids:
            return [], []

        cited_set = set(cited_product_ids)
        by_id: dict[str, ProductOut] = {
            p.product_id: p for p in decision.selected_products if p.product_id in cited_set
        }

        stated_prices: list[StatedPrice] = []
        if include_prices_for_cited:
            for pid in cited_product_ids:
                prod = by_id.get(pid)
                if prod is not None:
                    stated_prices.append(
                        StatedPrice(product_id=prod.product_id, price_inr=int(prod.price_inr))
                    )

        stated_facts: list[StatedFact] = []
        seen_pairs: set[tuple[str, str]] = set()

        def _add_fact(pid: str, field: str, val: object) -> None:
            if pid not in cited_set or val is None or isinstance(val, dict):
                return
            if (pid, field) in seen_pairs:
                return
            seen_pairs.add((pid, field))
            stated_facts.append(StatedFact(product_id=pid, field=field, value=val))

        if decision.action == FinalAction.ANSWER:
            # 1. Emit all verified SupportedFactItems from DecisionResult
            for sf in decision.supported_facts:
                if sf.product_id in by_id:
                    prod = by_id[sf.product_id]
                    is_pres, auth_val = extract_authoritative_field(prod, sf.field)
                    if is_pres and not isinstance(auth_val, dict):
                        _add_fact(sf.product_id, sf.field, auth_val)

            # 2. Ensure requested fields (including discount_inr / mrp_inr / stock_status) are present on cited products
            for pid in cited_product_ids:
                prod = by_id.get(pid)
                if prod is None:
                    continue
                _add_fact(pid, "stock_status", prod.stock_status.value)
                for req_f in decision.facts_requested:
                    if req_f == "price_inr":
                        continue
                    if req_f == "discount_inr":
                        _add_fact(pid, "discount_inr", int(prod.mrp_inr - prod.price_inr))
                        _add_fact(pid, "mrp_inr", int(prod.mrp_inr))
                    else:
                        is_pres, auth_val = extract_authoritative_field(prod, req_f)
                        if is_pres and not isinstance(auth_val, dict):
                            _add_fact(pid, req_f, auth_val)

        return stated_prices, stated_facts
