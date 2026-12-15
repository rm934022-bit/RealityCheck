"""PriceValidator preventing structured or free-text rupee price hallucinations (-3 penalty guard)."""

from __future__ import annotations

import re
import unicodedata

from app.schemas.api import ProductOut
from app.schemas.submission import StatedPrice

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# Immutable product identifier span pattern (must NEVER be altered by currency/budget regexes)
_SKU_IDENT_RE = re.compile(r"\bSKU-[A-Z0-9]{4,16}\b", re.IGNORECASE)
_INDEX_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _alpha_token(idx: int) -> str:
    """Encode an integer index without digits or 'RS'/'INR' substrings so regexes never match inside placeholders."""
    out: list[str] = []
    n = idx
    for _ in range(4):
        out.append(_INDEX_ALPHA[n % 26])
        n //= 26
    return "".join(out)


def mask_product_identifiers(text: str) -> tuple[str, dict[str, str]]:
    """Replace complete product identifiers (e.g. SKU-RS6WOT7G, SKU-4CTINR8P) with safe inert tokens."""
    mapping: dict[str, str] = {}

    def _sub(m: re.Match[str]) -> str:
        tok = f"__SKUTOK_{_alpha_token(len(mapping))}__"
        mapping[tok] = m.group(0)
        return tok

    masked = _SKU_IDENT_RE.sub(_sub, text or "")
    return masked, mapping


def restore_product_identifiers(text: str, mapping: dict[str, str]) -> str:
    """Restore original product identifiers verbatim after currency processing."""
    out = text
    for tok, orig in mapping.items():
        out = out.replace(tok, orig)
    return out


# Exact rupee-amount and shopper-number patterns aligned with official R3 rupee rules
_CURRENCY_RE = re.compile(
    r"(?:₹|₨|\brs|\binr|\brup(?:ee|ees|aye|aiye|aiya|eya|iya|ye|yon)\b)[\s.:\-]*([0-9][0-9,]*(?:\.[0-9]+)?)(k(?![a-z]))?"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)(k(?![a-z]))?\s*(?:/-|rs\b\.?|inr\b|rup[aei]\w*)",
    re.IGNORECASE,
)
_SHOPPER_NUM_RE = re.compile(
    r"([0-9][0-9,]*(?:\.[0-9]+)?)(k(?![a-z]))?(\s*(?:w|watt|mm|cm|inch|in|l|ltr|litre|liter|ml|kg|g|mah|"
    r"pcs|pieces?|gb|ton|saal|years?|y|spf|x|tc)\b)?",
    re.IGNORECASE,
)


def _parse_amount(num_s: str, k_s: str | None) -> float:
    v = float(num_s.replace(",", ""))
    return v * 1000.0 if k_s else v


def extract_conversation_budget_numbers(conversation_queries: list[str]) -> set[float]:
    nums: set[float] = set()
    for txt in conversation_queries:
        masked, _ = mask_product_identifiers(txt or "")
        norm = unicodedata.normalize("NFKC", masked).translate(_DEVANAGARI_DIGITS)
        for m in _SHOPPER_NUM_RE.finditer(norm):
            if m.group(3):
                continue
            try:
                nums.add(_parse_amount(m.group(1), m.group(2)))
                nums.add(_parse_amount(m.group(1), None))
            except ValueError:
                pass
    return nums


def extract_free_text_rupee_amounts(text: str) -> list[float]:
    out: list[float] = []
    masked, _ = mask_product_identifiers(text or "")
    norm = unicodedata.normalize("NFKC", masked).translate(_DEVANAGARI_DIGITS)
    for m in _CURRENCY_RE.finditer(norm):
        if m.group(1):
            out.append(_parse_amount(m.group(1), m.group(2)))
        elif m.group(3):
            out.append(_parse_amount(m.group(3), m.group(4)))
    return out


class PriceValidator:
    """Validates and sanitizes stated_prices and free-text rupee figures against cited authoritative evidence."""

    def __init__(self, *, policy_rupee_amounts: set[float]) -> None:
        self._policy_amounts = set(policy_rupee_amounts)

    def validate_and_repair(
        self,
        *,
        answer_text: str,
        cited_products_by_id: dict[str, ProductOut],
        cited_product_ids: list[str],
        cited_policy_sections: list[str],
        stated_prices: list[StatedPrice],
        conversation_queries: list[str],
    ) -> tuple[str, list[StatedPrice], list[str]]:
        adjustments: list[str] = []
        cited_set = set(cited_product_ids)

        # 1. Verify every StatedPrice belongs to a cited SKU and matches exact catalogue price_inr
        clean_prices: list[StatedPrice] = []
        seen_pids: set[str] = set()
        for sp in stated_prices:
            if sp.product_id not in cited_set or sp.product_id not in cited_products_by_id:
                adjustments.append(f"Removed un-cited stated_price for {sp.product_id}.")
                continue
            if sp.product_id in seen_pids:
                continue
            seen_pids.add(sp.product_id)
            auth_price = int(cited_products_by_id[sp.product_id].price_inr)
            if abs(float(sp.price_inr) - float(auth_price)) > 0.5:
                adjustments.append(
                    f"Corrected stated_price for {sp.product_id} from {sp.price_inr} to authoritative {auth_price}."
                )
            clean_prices.append(StatedPrice(product_id=sp.product_id, price_inr=auth_price))

        # 2. Compute exact allowed free-text rupee amounts
        allowed: set[float] = extract_conversation_budget_numbers(conversation_queries)
        if cited_policy_sections:
            allowed |= self._policy_amounts
        for pid in cited_product_ids:
            prod = cited_products_by_id.get(pid)
            if prod is not None:
                pr = float(prod.price_inr)
                mrp = float(prod.mrp_inr)
                allowed |= {pr, mrp, mrp - pr}

        # 3. Inspect free-text rupee amounts in answer_text and neutralize any ungrounded currency token
        masked_text, sku_map = mask_product_identifiers(answer_text or "")
        norm_text = unicodedata.normalize("NFKC", masked_text).translate(_DEVANAGARI_DIGITS)

        def _check_currency_match(m: re.Match[str]) -> str:
            amt = _parse_amount(m.group(1), m.group(2)) if m.group(1) else _parse_amount(m.group(3), m.group(4))
            if any(abs(amt - x) <= 0.5 for x in allowed):
                return m.group(0)
            adjustments.append(f"Neutralized ungrounded free-text currency token {m.group(0)!r}.")
            raw_num = (m.group(1) or m.group(3) or "").strip()
            return raw_num

        if extract_free_text_rupee_amounts(answer_text or ""):
            safe_masked = _CURRENCY_RE.sub(_check_currency_match, norm_text)
            if adjustments and safe_masked != norm_text:
                return restore_product_identifiers(safe_masked, sku_map), clean_prices, adjustments
        return answer_text, clean_prices, adjustments
