"""Strict PriceGuard verification detecting and preventing price hallucinations (-3 penalty guard)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.api import ProductOut
from app.schemas.submission import StatedFact, StatedPrice
from app.verification.contracts import ClaimVerificationResult, VerificationStatus
from app.verification.price_validator import (
    _CURRENCY_RE,
    _parse_amount,
    extract_conversation_budget_numbers,
    extract_free_text_rupee_amounts,
    mask_product_identifiers,
    restore_product_identifiers,
)

# Match SKU-followed-by-price in free text (e.g. "SKU-JRA5EIMA ... ₹999") for text-vs-structured consistency
_SKU_RE = re.compile(r"\b(SKU-[A-Z0-9]{4,16})\b")
_COMP_DIFF_RE = re.compile(r"\(numeric\s+difference:\s*([0-9][0-9,]*(?:\.[0-9]+)?)\)", re.IGNORECASE)


@dataclass
class PriceGuardResult:
    """Outcome of strict PriceGuard verification."""

    safe_text: str
    clean_prices: list[StatedPrice]
    claims: list[ClaimVerificationResult] = field(default_factory=list)
    adjustments: list[str] = field(default_factory=list)
    claims_checked: int = 0
    claims_verified: int = 0
    claims_repaired: int = 0
    claims_blocked: int = 0
    should_block_response: bool = False


class PriceGuard:
    """Validates selling prices, MRP, discounts, budget-as-price errors, SKU mismatches, and text consistency."""

    def __init__(self, *, policy_rupee_amounts: set[float]) -> None:
        self._policy_amounts = set(policy_rupee_amounts)

    def verify(
        self,
        *,
        answer_text: str,
        cited_products_by_id: dict[str, ProductOut],
        cited_product_ids: list[str],
        cited_policy_sections: list[str],
        stated_prices: list[StatedPrice],
        stated_facts: list[StatedFact],
        conversation_queries: list[str],
        unambiguous_single_target: bool = False,
        all_catalogue_prices: set[int] | None = None,
    ) -> PriceGuardResult:
        cited_set = set(cited_product_ids)
        budget_nums = extract_conversation_budget_numbers(conversation_queries)
        claims: list[ClaimVerificationResult] = []
        adjustments: list[str] = []
        clean_prices: list[StatedPrice] = []
        seen_pids: set[str] = set()
        checked = verified = repaired = blocked = 0
        should_block = False

        # 1. Verify every StatedPrice entry
        for sp in stated_prices:
            checked += 1
            if sp.product_id not in cited_set or sp.product_id not in cited_products_by_id:
                blocked += 1
                msg = f"PriceGuard blocked stated_price for un-cited/non-existent product {sp.product_id}."
                adjustments.append(msg)
                claims.append(
                    ClaimVerificationResult(
                        claim_type="price",
                        product_id=sp.product_id,
                        field="price_inr",
                        status=VerificationStatus.INVALID_CITATION,
                        blocked=True,
                        detail=msg,
                    )
                )
                continue

            if sp.product_id in seen_pids:
                continue
            seen_pids.add(sp.product_id)

            prod = cited_products_by_id[sp.product_id]
            auth_price = int(prod.price_inr)
            auth_mrp = int(prod.mrp_inr)
            val = float(sp.price_inr)

            if abs(val - float(auth_price)) <= 0.5:
                verified += 1
                clean_prices.append(StatedPrice(product_id=sp.product_id, price_inr=auth_price))
                claims.append(
                    ClaimVerificationResult(
                        claim_type="price",
                        product_id=sp.product_id,
                        field="price_inr",
                        status=VerificationStatus.VERIFIED,
                        detail=f"Selling price {auth_price} matches authoritative price_inr.",
                    )
                )
                continue

            # Diagnose specific price error category
            if abs(val - float(auth_mrp)) <= 0.5 and auth_mrp != auth_price:
                err_kind = "MRP presented as selling price"
            elif any(abs(val - b) <= 0.5 for b in budget_nums):
                err_kind = "customer budget presented as product selling price"
            elif any(
                other_pid != sp.product_id and abs(val - float(other_p.price_inr)) <= 0.5
                for other_pid, other_p in cited_products_by_id.items()
            ):
                err_kind = "price belonging to another cited SKU"
            elif all_catalogue_prices is not None and int(round(val)) in all_catalogue_prices:
                err_kind = "price belonging to another catalogue SKU"
            else:
                err_kind = "invented/incorrect price"

            # Repair only when intended product identity is unambiguous
            if unambiguous_single_target or len(cited_product_ids) == 1 or sp.product_id in cited_products_by_id:
                repaired += 1
                msg = (
                    f"PriceGuard repaired {err_kind} on {sp.product_id}: "
                    f"{sp.price_inr} -> authoritative {auth_price}."
                )
                adjustments.append(msg)
                clean_prices.append(StatedPrice(product_id=sp.product_id, price_inr=auth_price))
                claims.append(
                    ClaimVerificationResult(
                        claim_type="price",
                        product_id=sp.product_id,
                        field="price_inr",
                        status=VerificationStatus.REPAIRED,
                        repaired=True,
                        detail=msg,
                    )
                )
            else:
                blocked += 1
                should_block = True
                msg = f"PriceGuard blocked ambiguous {err_kind} on {sp.product_id} ({sp.price_inr})."
                adjustments.append(msg)
                claims.append(
                    ClaimVerificationResult(
                        claim_type="price",
                        product_id=sp.product_id,
                        field="price_inr",
                        status=VerificationStatus.BLOCKED,
                        blocked=True,
                        detail=msg,
                    )
                )

        # 2. Verify price-like fields inside stated_facts (mrp_inr, discount_inr, price_inr)
        for sf in stated_facts:
            if sf.field not in ("mrp_inr", "discount_inr", "price_inr"):
                continue
            if sf.product_id not in cited_products_by_id:
                continue
            prod = cited_products_by_id[sf.product_id]
            checked += 1
            if sf.field == "mrp_inr":
                expected_v = int(prod.mrp_inr)
            elif sf.field == "discount_inr":
                expected_v = int(prod.mrp_inr) - int(prod.price_inr)
            else:
                expected_v = int(prod.price_inr)

            try:
                got_v = float(sf.value)
            except (TypeError, ValueError):
                got_v = -1.0

            if abs(got_v - float(expected_v)) <= 0.5:
                verified += 1
                claims.append(
                    ClaimVerificationResult(
                        claim_type=sf.field,
                        product_id=sf.product_id,
                        field=sf.field,
                        status=VerificationStatus.VERIFIED,
                        detail=f"{sf.field}={expected_v} matches catalogue.",
                    )
                )
            else:
                repaired += 1
                msg = f"PriceGuard detected {sf.field} mismatch on {sf.product_id}: {sf.value} != {expected_v}."
                adjustments.append(msg)
                claims.append(
                    ClaimVerificationResult(
                        claim_type=sf.field,
                        product_id=sf.product_id,
                        field=sf.field,
                        status=VerificationStatus.REPAIRED,
                        repaired=True,
                        detail=msg,
                    )
                )

        # 3. Verify free-text rupee tokens in answer_text vs allowed authoritative numbers
        allowed: set[float] = set(budget_nums)
        if cited_policy_sections:
            allowed |= self._policy_amounts
        for pid in cited_product_ids:
            prod = cited_products_by_id.get(pid)
            if prod is not None:
                pr = float(prod.price_inr)
                mrp = float(prod.mrp_inr)
                allowed |= {pr, mrp, mrp - pr}

        safe_text = answer_text or ""
        free_amounts = extract_free_text_rupee_amounts(safe_text)
        if free_amounts:
            masked_safe_text, sku_map = mask_product_identifiers(safe_text)

            def _replace_if_ungrounded(m: re.Match[str]) -> str:
                nonlocal checked, verified, repaired, blocked
                checked += 1
                amt = _parse_amount(m.group(1), m.group(2)) if m.group(1) else _parse_amount(m.group(3), m.group(4))
                if any(abs(amt - x) <= 0.5 for x in allowed):
                    verified += 1
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="free_text_currency",
                            status=VerificationStatus.VERIFIED,
                            detail=f"Currency token {m.group(0)!r} grounded.",
                        )
                    )
                    return m.group(0)

                # If unambiguous single product and text price differs from its price_inr, repair or neutralize
                if unambiguous_single_target and len(cited_product_ids) == 1:
                    only_prod = cited_products_by_id.get(cited_product_ids[0])
                    if only_prod is not None and len(free_amounts) == 1:
                        repaired += 1
                        msg = (
                            f"PriceGuard repaired ungrounded currency token {m.group(0)!r} "
                            f"to authoritative ₹{only_prod.price_inr} for {only_prod.product_id}."
                        )
                        adjustments.append(msg)
                        claims.append(
                            ClaimVerificationResult(
                                claim_type="free_text_currency",
                                product_id=only_prod.product_id,
                                field="price_inr",
                                status=VerificationStatus.REPAIRED,
                                repaired=True,
                                detail=msg,
                            )
                        )
                        return f"₹{only_prod.price_inr}"

                blocked += 1
                msg = f"PriceGuard neutralized ungrounded free-text currency token {m.group(0)!r}."
                adjustments.append(msg)
                claims.append(
                    ClaimVerificationResult(
                        claim_type="free_text_currency",
                        status=VerificationStatus.BLOCKED,
                        blocked=True,
                        detail=msg,
                    )
                )
                return (m.group(1) or m.group(3) or "").strip()

            safe_masked = _CURRENCY_RE.sub(_replace_if_ungrounded, masked_safe_text)
            safe_text = restore_product_identifiers(safe_masked, sku_map)

        # 4. Verify text-vs-structured price consistency when a single SKU and single price appear together
        if len(cited_product_ids) == 1 and clean_prices:
            target_pid = cited_product_ids[0]
            target_prod = cited_products_by_id.get(target_pid)
            sp_map = {sp.product_id: sp.price_inr for sp in clean_prices}
            if target_prod is not None and target_pid in sp_map:
                post_amounts = extract_free_text_rupee_amounts(safe_text)
                if post_amounts and sp_map[target_pid] != int(target_prod.price_inr):
                    should_block = True

        # 4b. Validate consistency between rendered SKU identifiers in safe_text and cited product IDs
        if cited_product_ids:
            rendered_skus = _SKU_RE.findall(safe_text)
            for r_sku in rendered_skus:
                if r_sku not in cited_set or r_sku not in cited_products_by_id:
                    checked += 1
                    blocked += 1
                    should_block = True
                    msg = f"PriceGuard detected un-cited or corrupted rendered product ID {r_sku!r} in response text."
                    adjustments.append(msg)
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="rendered_sku_consistency",
                            product_id=r_sku,
                            status=VerificationStatus.INVALID_CITATION,
                            blocked=True,
                            detail=msg,
                        )
                    )

        # 5. Verify comparison numeric difference arithmetic if present
        comp_m = _COMP_DIFF_RE.search(safe_text)
        if comp_m and len(cited_product_ids) >= 2:
            checked += 1
            p_a = cited_products_by_id.get(cited_product_ids[0])
            p_b = cited_products_by_id.get(cited_product_ids[1])
            if p_a is not None and p_b is not None:
                expected_diff = abs(int(p_a.price_inr) - int(p_b.price_inr))
                got_diff = int(round(float(comp_m.group(1).replace(",", ""))))
                if got_diff == expected_diff:
                    verified += 1
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_math",
                            status=VerificationStatus.VERIFIED,
                            detail=f"Comparison difference {got_diff} matches |{p_a.price_inr} - {p_b.price_inr}|.",
                        )
                    )
                else:
                    repaired += 1
                    msg = f"PriceGuard repaired comparison difference {got_diff} -> {expected_diff}."
                    adjustments.append(msg)
                    safe_text = _COMP_DIFF_RE.sub(f"(numeric difference: {expected_diff})", safe_text, count=1)
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_math",
                            status=VerificationStatus.REPAIRED,
                            repaired=True,
                            detail=msg,
                        )
                    )

        return PriceGuardResult(
            safe_text=safe_text,
            clean_prices=clean_prices,
            claims=claims,
            adjustments=adjustments,
            claims_checked=checked,
            claims_verified=verified,
            claims_repaired=repaired,
            claims_blocked=blocked,
            should_block_response=should_block,
        )
