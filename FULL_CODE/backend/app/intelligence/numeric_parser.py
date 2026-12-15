"""Numeric expression, budget boundary, model-number guard, and dimensional unit parser."""

from __future__ import annotations

import re
import unicodedata

from app.intelligence.attribute_registry import AttributeRegistry
from app.intelligence.contracts import NumericRole, ParsedNumericExpression
from app.retrieval.contracts import ResolvedEntity

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Unit guard ensuring measurements (65W, 500ml, 6mm, 10kg, 100 pcs, 12 months, 4.5 stars) are NEVER parsed as rupee budgets
_MEASUREMENT_TAIL_GUARD = (
    r"(?![0-9])(?!,[0-9])(?!\s*(?:mah|watts?|w|millilit(?:re|er)s?|ml|lit(?:re|er)s?|ltrs?|l|"
    r"millimet(?:re|er)s?|mm|centimet(?:re|er)s?|cm|inches|inch|in(?!\s+stock)|feet|foot|ft|met(?:re|er)s?|m|"
    r"kilograms?|kgs?|kg|grams?|gms?|gm|g|pieces?|pcs?|pc|packs?|minutes?|mins?|min|hours?|hrs?|hr|"
    r"days?|din|months?|mahine|years?|saal|yr|yrs|gsm|tc|dpi|slices?|jars?|spf|stars?|rating)\b)"
)

_NUM_TOKEN = r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k(?![a-z]))?"
_CUR_PREFIX = r"(?:₹|₨|\brs\.?\s*|\binr\s*)"
_CUR_SUFFIX = r"(?:\s*(?:/-|rs\.?\b|inr\b|rupees?\b|rupaye\b|rupaiye\b|bucks?\b))"

_POLICY_ORDER_VALUE_CONTEXT_RE = re.compile(
    r"\b(?:shipping|delivery|cod|cash\s+on\s+delivery|pin\s*code|pincode|order\s+(?:worth|value|total|above|below|under|of)|cart\s+(?:worth|value|total)|bill|coupon|discount\s+code)\b",
    re.IGNORECASE,
)
_BARE_K_BUDGET_RE = re.compile(r"\b([0-9]+(?:\.[0-9]+)?)\s*(k)\b" + _MEASUREMENT_TAIL_GUARD, re.IGNORECASE)
_BARE_INT_BUDGET_RE = re.compile(r"(?<![A-Za-z0-9\-₹.,])\b([1-9][0-9]{2,4})\b" + _MEASUREMENT_TAIL_GUARD)

# Budget patterns enforcing strict (<, >) vs inclusive (<=, >=, between) boundaries (Section 8)
_BETWEEN_BUDGET_RE = re.compile(
    r"\b(?:between|from|b/w)?\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s*(?:to|and|se|\-)\s*"
    + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?" + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Strict upper bound: "under ₹1000", "below 1000", "less than 1000", "cheaper than 1000", "1000 se kam", "1000 se niche"
_STRICT_LT_BUDGET_RE = re.compile(
    r"(?:\b(?:under|below|less\s+than|cheaper\s+than|lower\s+than)\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?"
    r"|" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s+se\s+(?:kam|niche|neeche))"
    + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Inclusive upper bound: "up to ₹1000", "upto 1000", "maximum 1000", "at most 1000", "budget 4000", "1000 tak", "1000 or less"
_INCLUSIVE_LTE_BUDGET_RE = re.compile(
    r"(?:\b(?:up\s*to|upto|at\s+most|maximum|max|budget\s*(?:of|is|:)?)\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?"
    r"|" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s+(?:tak|or\s+less|ya\s+usse\s+kam))"
    + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Colloquial upper bound ("600 ke andar", "within 600") -> documented inclusive <= convention with boundary_uncertain=True
_COLLOQUIAL_LTE_BUDGET_RE = re.compile(
    r"(?:\b(?:within|around|approx(?:imately)?)\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?"
    r"|" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s*(?:ke\s+andar|k\s+andar|andar|ke\s+aas\s*paas))"
    + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Strict lower bound: "above ₹1000", "over 1000", "more than 1000", "greater than 1000", "1000 se zyada", "1000 se upar"
_STRICT_GT_BUDGET_RE = re.compile(
    r"(?:\b(?:above|over|more\s+than|greater\s+than|higher\s+than)\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?"
    r"|" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s+se\s+(?:zyada|jyada|upar|adhik))"
    + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Inclusive lower bound: "at least ₹1000", "minimum 1000", "1000 or more", "kam se kam 1000"
_INCLUSIVE_GTE_BUDGET_RE = re.compile(
    r"(?:\b(?:at\s+least|minimum|min|kam\s+se\s+kam)\s*" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?"
    r"|" + _CUR_PREFIX + r"?\s*" + _NUM_TOKEN + _CUR_SUFFIX + r"?\s+(?:or\s+more|ya\s+usse\s+zyada|\+))"
    + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

# Exact currency mention (e.g. "for ₹499", "Rs 1500 wala") when no inequality operator surrounds it
_EXACT_CURRENCY_RE = re.compile(
    r"(?:" + _CUR_PREFIX + r"\s*" + _NUM_TOKEN + r"|" + _NUM_TOKEN + _CUR_SUFFIX + r")" + _MEASUREMENT_TAIL_GUARD,
    re.IGNORECASE,
)

_RATING_RE = re.compile(
    r"(?:\b(?:rating|rated)\s*(?:above|over|at\s+least|>=|>)?\s*([1-5](?:\.[0-9])?)\s*\+?"
    r"|\b([1-5](?:\.[0-9])?)\s*\+?\s*(?:star|stars)\b)",
    re.IGNORECASE,
)

_SPF_RE = re.compile(r"\bspf\s*(\d{2,3})\s*(\+?)?", re.IGNORECASE)
_PACK_RE = re.compile(r"\b(?:pack\s+of\s+(\d+)|(\d+)\s*[\-\s]?packs?|set\s+of\s+(\d+))\b", re.IGNORECASE)
_PINCODE_RE = re.compile(r"\b(?:pin\s*codes?|pincodes?)\s*(\d{6})\b|\b(\d{6})\s*(?:pin\s*code|pincode)\b", re.IGNORECASE)
_AGE_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+\s*(?:years?(?:\s+old)?|yrs?(?:\s+old)?|saal)|(?:years?\s+old|yrs?\s+old|saal\s+k[aei]))\b",
    re.IGNORECASE,
)
_SERIES_ID_RE = re.compile(r"\b(X\d+|[1-9]00)\b")

_UNIT_EXPR_RE = re.compile(
    r"(?<![A-Za-z0-9\-₹,])(?<!\brs )(?<!\brs\. )(?<!\binr )([0-9][0-9,]*(?:\.[0-9]+)?)\s*"
    r"(mah|watts?|w|millilit(?:re|er)s?|ml|lit(?:re|er)s?|ltrs?|l|"
    r"millimet(?:re|er)s?|mm|centimet(?:re|er)s?|cm|inches|inch|in|"
    r"feet|foot|ft|met(?:re|er)s?|m|kilograms?|kgs?|kg|grams?|gms?|gm|g|"
    r"pieces?|pcs?|pc|minutes?|mins?|min|hours?|hrs?|hr|"
    r"months?|mahine|years?|saal|gsm|tc|dpi|slices?|jars?|wheels?|ports?|containers?)\b"
    r"(?!\s+(?:stock|the|a|an|my|your|black|white|blue|red|green)\b)",
    re.IGNORECASE,
)

_CANON_UNIT: dict[str, str] = {
    "w": "w", "watt": "w", "watts": "w",
    "ml": "ml", "millilitre": "ml", "milliliter": "ml", "millilitres": "ml", "millisters": "ml", "milliliters": "ml",
    "l": "l", "ltr": "l", "ltrs": "l", "litre": "l", "liter": "l", "litres": "l", "liters": "l",
    "mah": "mah",
    "mm": "mm", "millimetre": "mm", "millimeter": "mm", "millimetres": "mm", "millimeters": "mm",
    "cm": "cm", "centimetre": "cm", "centimeter": "cm", "centimetres": "cm", "centimeters": "cm",
    "m": "m", "metre": "m", "meter": "m", "metres": "m", "meters": "m",
    "in": "in", "inch": "in", "inches": "in",
    "ft": "ft", "foot": "ft", "feet": "ft",
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g",
    "piece": "pieces", "pieces": "pieces", "pc": "pieces", "pcs": "pieces",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
    "month": "months", "months": "months", "mahine": "months",
    "year": "years", "years": "years", "saal": "years",
    "gsm": "gsm", "tc": "tc", "dpi": "dpi",
    "slice": "slices", "slices": "slices",
    "jar": "jars", "jars": "jars",
    "wheel": "wheels", "wheels": "wheels",
    "port": "ports", "ports": "ports",
    "container": "containers", "containers": "containers",
}

_UNIT_TO_ROLE: dict[str, NumericRole] = {
    "w": NumericRole.POWER_WATTAGE,
    "ml": NumericRole.CAPACITY_VOLUME,
    "l": NumericRole.CAPACITY_VOLUME,
    "mah": NumericRole.BATTERY_CAPACITY,
    "hours": NumericRole.BATTERY_DURATION,
    "min": NumericRole.BATTERY_DURATION,
    "kg": NumericRole.WEIGHT,
    "g": NumericRole.WEIGHT,
    "mm": NumericRole.DIMENSION,
    "cm": NumericRole.DIMENSION,
    "m": NumericRole.DIMENSION,
    "in": NumericRole.DIMENSION,
    "ft": NumericRole.DIMENSION,
    "pieces": NumericRole.PIECE_COUNT,
    "months": NumericRole.WARRANTY_DURATION,
    "years": NumericRole.WARRANTY_DURATION,
    "gsm": NumericRole.DIMENSION,
    "tc": NumericRole.DIMENSION,
    "dpi": NumericRole.SPEED_OR_SETTING,
    "slices": NumericRole.CAPACITY_VOLUME,
    "jars": NumericRole.CAPACITY_VOLUME,
    "wheels": NumericRole.DIMENSION,
    "ports": NumericRole.SPEED_OR_SETTING,
    "containers": NumericRole.PACK_QUANTITY,
}

# Primary candidate attribute keys per unit (before taxonomy disambiguation)
_UNIT_CANDIDATE_KEYS: dict[str, list[str]] = {
    "w": ["output_w", "wattage_w"],
    "ml": ["volume_ml", "capacity_ml"],
    "l": ["capacity_l"],
    "mah": ["capacity_mah"],
    "mm": ["thickness_mm", "sweep_mm", "tip_mm"],
    "cm": ["diameter_cm", "height_cm", "length_cm"],
    "m": ["length_m", "cable_length_m", "saree_length_m", "range_m"],
    "in": ["fits_laptop_upto_in"],
    "ft": ["length_ft"],
    "g": ["weight_g"],
    "kg": ["weight_kg"],
    "pieces": ["pieces", "pack_of"],
    "min": ["runtime_min"],
    "hours": ["battery_life_hours"],
    "months": ["warranty_months"],
    "years": ["warranty_months"],
    "gsm": ["gsm"],
    "tc": ["thread_count"],
    "dpi": ["dpi"],
    "slices": ["slices"],
    "jars": ["jars"],
    "wheels": ["wheels"],
    "ports": ["ports"],
    "containers": ["containers"],
}


def _parse_num(num_str: str, k_suffix: str | None = None) -> int | float:
    cleaned = num_str.replace(",", "").strip()
    val = float(cleaned)
    if k_suffix:
        val *= 1000.0
    if val.is_integer():
        return int(round(val))
    return round(val, 4)


def _convert_dimensionally_valid(
    value: int | float,
    canonical_unit: str,
    target_attr_key: str | None,
) -> tuple[int | float | None, str | None]:
    """Perform ONLY dimensionally valid conversions when target attribute stores a different scale unit."""
    if not target_attr_key:
        if canonical_unit == "years":
            conv = value * 12
            return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "months")
        return None, None

    # Volume: L <-> ml
    if canonical_unit == "l" and target_attr_key in ("volume_ml", "capacity_ml"):
        conv = value * 1000
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "ml")
    if canonical_unit == "ml" and target_attr_key == "capacity_l":
        conv = value / 1000.0
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "l")

    # Length: cm <-> mm, m <-> cm
    if canonical_unit == "cm" and target_attr_key in ("thickness_mm", "sweep_mm", "tip_mm"):
        conv = value * 10
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "mm")
    if canonical_unit == "mm" and target_attr_key in ("diameter_cm", "height_cm", "length_cm"):
        conv = value / 10.0
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "cm")
    if canonical_unit == "cm" and target_attr_key in ("length_m", "cable_length_m", "saree_length_m", "range_m"):
        conv = value / 100.0
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "m")

    # Mass: kg <-> g
    if canonical_unit == "kg" and target_attr_key == "weight_g":
        conv = value * 1000
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "g")
    if canonical_unit == "g" and target_attr_key == "weight_kg":
        conv = value / 1000.0
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "kg")

    # Duration: years -> months (warranty_months)
    if canonical_unit == "years" and target_attr_key == "warranty_months":
        conv = value * 12
        return (int(round(conv)) if float(conv).is_integer() else round(conv, 4), "months")

    return None, None


class NumericExpressionParser:
    """Parses numeric budgets, units, ratings, pack counts, and model numbers without conflation."""

    def __init__(self, attribute_registry: AttributeRegistry) -> None:
        self._reg = attribute_registry

    def parse(
        self,
        raw_query: str,
        *,
        resolved_entities: list[ResolvedEntity],
        category: str | None = None,
        sub_category: str | None = None,
    ) -> list[ParsedNumericExpression]:
        if not raw_query or not raw_query.strip():
            return []

        clean = unicodedata.normalize("NFKC", raw_query).translate(_DEVANAGARI_DIGITS)
        results: list[ParsedNumericExpression] = []
        occupied_spans: list[tuple[int, int]] = []

        def _claim(start: int, end: int) -> bool:
            if any(not (end <= s or start >= e) for s, e in occupied_spans):
                return False
            occupied_spans.append((start, end))
            return True

        # 0. Protect complete SKU identifiers from currency, unit, and PIN parsing
        for sku_m in re.finditer(r"\bSKU-[A-Z0-9]{4,16}\b", clean, flags=re.IGNORECASE):
            _claim(sku_m.start(), sku_m.end())

        # 1. Protect model numbers / product-line series identifiers FIRST (e.g. 'DriftEdge 900', 'ZephyrFusion 200', 'X2', 'Note 13')
        for ent in resolved_entities:
            if ent.entity_type == "product_line":
                for sm in _SERIES_ID_RE.finditer(ent.canonical_value):
                    tok = sm.group(1)
                    for qm in re.finditer(rf"\b{re.escape(tok)}\b", clean, flags=re.IGNORECASE):
                        if _claim(qm.start(), qm.end()):
                            num_v: int | float = int(tok[1:]) if tok.upper().startswith("X") else int(tok)
                            results.append(
                                ParsedNumericExpression(
                                    raw_span=qm.group(0),
                                    value=num_v,
                                    role=NumericRole.PRODUCT_SERIES,
                                    mapped_field="product_line",
                                )
                            )

        # Also protect external phone/device model numbers like 'redmi note 13', 'iphone 16', 'galaxy s24'
        for ext_m in re.finditer(
            r"\b(?:note|iphone|galaxy\s+s|pixel|oneplus)\s*(\d{1,2})\b",
            clean,
            flags=re.IGNORECASE,
        ):
            if _claim(ext_m.start(1), ext_m.end(1)):
                results.append(
                    ParsedNumericExpression(
                        raw_span=ext_m.group(0),
                        value=int(ext_m.group(1)),
                        role=NumericRole.MODEL_IDENTIFIER,
                    )
                )

        # Guard 6-digit PIN codes before numeric/budget extraction
        for pm in _PINCODE_RE.finditer(clean):
            _claim(pm.start(), pm.end())

        # 2. Age-group expressions ('8+ years', '8 year old')
        for am in _AGE_RE.finditer(clean):
            if _claim(am.start(), am.end()):
                results.append(
                    ParsedNumericExpression(
                        raw_span=am.group(0),
                        value=int(am.group(1)),
                        raw_unit="years",
                        canonical_unit="years",
                        role=NumericRole.AGE_GROUP,
                        mapped_field="age_group",
                        operator="eq",
                    )
                )

        # 3. SPF expressions ('SPF 50')
        for sm in _SPF_RE.finditer(clean):
            if _claim(sm.start(), sm.end()):
                results.append(
                    ParsedNumericExpression(
                        raw_span=sm.group(0),
                        value=int(sm.group(1)),
                        raw_unit="spf",
                        canonical_unit="spf",
                        role=NumericRole.SPF_RATING,
                        mapped_field="spf",
                        operator="eq",
                    )
                )

        # 4. Rating thresholds ('4.5 stars', 'rating above 4')
        for rm in _RATING_RE.finditer(clean):
            if _claim(rm.start(), rm.end()):
                r_val = float(rm.group(1) or rm.group(2))
                results.append(
                    ParsedNumericExpression(
                        raw_span=rm.group(0),
                        value=r_val,
                        raw_unit="stars",
                        canonical_unit="stars",
                        role=NumericRole.RATING_THRESHOLD,
                        mapped_field="rating",
                        operator="gte",
                    )
                )

        # 5. Pack / Set quantities ('10 pack', 'pack of 12', 'set of 3')
        for pm in _PACK_RE.finditer(clean):
            if _claim(pm.start(), pm.end()):
                p_val = int(pm.group(1) or pm.group(2) or pm.group(3))
                cand_keys = self._reg.select_for_taxonomy(
                    ["pack_of", "pieces", "containers"],
                    category=category,
                    sub_category=sub_category,
                )
                results.append(
                    ParsedNumericExpression(
                        raw_span=pm.group(0),
                        value=p_val,
                        raw_unit="pack",
                        canonical_unit="pack",
                        role=NumericRole.PACK_QUANTITY,
                        mapped_field=cand_keys[0],
                        operator="eq",
                    )
                )

        # 6. Attached & separated physical/measurement unit expressions ('65W', '500 ml', '2 litres', '6 months', '100 pcs')
        for um in _UNIT_EXPR_RE.finditer(clean):
            if not _claim(um.start(), um.end()):
                continue
            num_val = _parse_num(um.group(1), None)
            raw_u = um.group(2).lower()
            canon_u = _CANON_UNIT.get(raw_u, raw_u)
            role = _UNIT_TO_ROLE.get(canon_u, NumericRole.DIMENSION)

            cand_keys = _UNIT_CANDIDATE_KEYS.get(canon_u, [])
            selected_keys = self._reg.select_for_taxonomy(
                cand_keys,
                category=category,
                sub_category=sub_category,
            )
            # If the direct unit wasn't present in this subcategory, OR a sub-centimetre dimension on Yoga Mats refers to thickness_mm,
            # check dimensionally convertible sibling keys!
            target_key = selected_keys[0] if selected_keys else None
            needs_convertible_sibling = (
                sub_category
                and target_key
                and target_key in self._reg.specs
                and sub_category not in self._reg.specs[target_key].applicable_sub_categories
            ) or (
                canon_u == "cm"
                and sub_category == "Yoga Mats"
                and num_val <= 3.0
            )
            if needs_convertible_sibling:
                convertible_siblings = {
                    "l": ["volume_ml", "capacity_ml"],
                    "ml": ["capacity_l"],
                    "cm": ["thickness_mm", "sweep_mm"],
                    "mm": ["diameter_cm", "height_cm", "length_cm"],
                    "kg": ["weight_g"],
                    "g": ["weight_kg"],
                    "years": ["warranty_months"],
                }.get(canon_u, [])
                sib_match = self._reg.select_for_taxonomy(
                    convertible_siblings,
                    category=category,
                    sub_category=sub_category,
                )
                if sib_match and sib_match[0] in self._reg.specs and sub_category in self._reg.specs[sib_match[0]].applicable_sub_categories:
                    target_key = sib_match[0]

            conv_val, conv_unit = _convert_dimensionally_valid(num_val, canon_u, target_key)
            results.append(
                ParsedNumericExpression(
                    raw_span=um.group(0),
                    value=num_val,
                    raw_unit=raw_u,
                    canonical_unit=canon_u,
                    converted_value=conv_val,
                    converted_unit=conv_unit,
                    role=role,
                    mapped_field=target_key,
                    operator="eq",
                )
            )

        # 7. Price & Budget Range / Inequality Expressions (strictly distinguishing < vs <= and > vs >=)
        for bm in _BETWEEN_BUDGET_RE.finditer(clean):
            # Require an explicit range cue ('between', 'from', '₹', 'rs', 'price', 'budget', 'se', 'to') and non-trivial rupee scale
            span_low = bm.group(0).lower()
            explicit_between = bool(re.search(r"\b(?:between|b/w)\b", span_low))
            has_cue = explicit_between or any(
                w in clean.lower()
                for w in ("from", "₹", "rs", "inr", "rupee", "price", "budget", "range")
            ) or " se " in span_low
            lo_v = _parse_num(bm.group(1), bm.group(2))
            hi_v = _parse_num(bm.group(3), bm.group(4))
            if has_cue and (lo_v <= hi_v or explicit_between) and max(lo_v, hi_v) >= 20 and _claim(bm.start(), bm.end()):
                results.append(
                    ParsedNumericExpression(
                        raw_span=bm.group(0).strip(),
                        value=lo_v,
                        upper_value=hi_v,
                        raw_unit="INR",
                        canonical_unit="inr",
                        role=NumericRole.PRICE_BUDGET,
                        mapped_field="price_inr",
                        operator="between",
                    )
                )

        budget_patterns: tuple[tuple[re.Pattern[str], str, bool], ...] = (
            (_STRICT_LT_BUDGET_RE, "lt", False),
            (_INCLUSIVE_LTE_BUDGET_RE, "lte", False),
            (_COLLOQUIAL_LTE_BUDGET_RE, "lte", True),
            (_STRICT_GT_BUDGET_RE, "gt", False),
            (_INCLUSIVE_GTE_BUDGET_RE, "gte", False),
        )
        for rx, op_code, uncertain in budget_patterns:
            for m in rx.finditer(clean):
                if not _claim(m.start(), m.end()):
                    continue
                n_str = m.group(1) or m.group(3)
                k_str = m.group(2) or m.group(4)
                val = _parse_num(n_str, k_str)
                results.append(
                    ParsedNumericExpression(
                        raw_span=m.group(0).strip(),
                        value=val,
                        raw_unit="INR",
                        canonical_unit="inr",
                        role=NumericRole.PRICE_BUDGET,
                        mapped_field="price_inr",
                        operator=op_code,  # type: ignore[arg-type]
                        boundary_uncertain=uncertain,
                    )
                )

        # 8. Standalone exact rupee price mentions ('for ₹499', 'Rs. 1,299')
        for em in _EXACT_CURRENCY_RE.finditer(clean):
            if not _claim(em.start(), em.end()):
                continue
            n_str = em.group(1) or em.group(3)
            k_str = em.group(2) or em.group(4)
            val = _parse_num(n_str, k_str)
            results.append(
                ParsedNumericExpression(
                    raw_span=em.group(0).strip(),
                    value=val,
                    raw_unit="INR",
                    canonical_unit="inr",
                    role=NumericRole.EXACT_PRICE,
                    mapped_field="price_inr",
                    operator="eq",
                )
            )

        # 9. Bare numeric budget shorthand ('backpack 1500', 'earbuds 2k') when no policy/order context exists
        has_existing_budget = any(
            r.role in (NumericRole.PRICE_BUDGET, NumericRole.EXACT_PRICE) for r in results
        )
        if not has_existing_budget and not _POLICY_ORDER_VALUE_CONTEXT_RE.search(clean):
            for km in _BARE_K_BUDGET_RE.finditer(clean):
                if not _claim(km.start(), km.end()):
                    continue
                val = _parse_num(km.group(1), km.group(2))
                if val >= 100:
                    results.append(
                        ParsedNumericExpression(
                            raw_span=km.group(0).strip(),
                            value=val,
                            raw_unit="INR",
                            canonical_unit="inr",
                            role=NumericRole.PRICE_BUDGET,
                            mapped_field="price_inr",
                            operator="lte",
                            boundary_uncertain=True,
                        )
                    )
            if not any(r.role == NumericRole.PRICE_BUDGET for r in results):
                has_explicit_sku = bool(re.search(r"\bSKU-[A-Z0-9]{4,}\b", clean, re.IGNORECASE))
                if not has_explicit_sku:
                    for bm in _BARE_INT_BUDGET_RE.finditer(clean):
                        val = _parse_num(bm.group(1), None)
                        if 100 <= val <= 100000 and _claim(bm.start(), bm.end()):
                            results.append(
                                ParsedNumericExpression(
                                    raw_span=bm.group(0).strip(),
                                    value=val,
                                    raw_unit="INR",
                                    canonical_unit="inr",
                                    role=NumericRole.PRICE_BUDGET,
                                    mapped_field="price_inr",
                                    operator="lte",
                                    boundary_uncertain=True,
                                )
                            )
                            break

        return results
