"""Typed product constraint extraction, SQLite eligible-set filtering, and post-hydration verification."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.exceptions import InvalidFilterError
from app.database.connection import sqlite_session
from app.retrieval.contracts import (
    AttributeConstraint,
    CategoryGateSignal,
    ConstraintValidationResult,
    ProductConstraints,
    ResolvedEntity,
    SuperlativeSpec,
)
from app.retrieval.lexicon import MATERIAL_ATTRIBUTE_KEYS, CatalogueLexicon
from app.retrieval.normalizer import NormalizedQuery
from app.schemas.api import ProductOut
from app.schemas.catalogue import StockStatus

# Price budget patterns (carefully guarding measurement numbers with units like 65 W, 500 ml, 6 mm, 100 pieces)
_UNIT_GUARD = r"(?!\s*(?:w|ml|l|mah|mm|cm|m|in|ft|kg|g|pieces|pack|min|hours|months|gsm|tc|dpi|slices|jars|spf)\b)"

_RANGE_BUDGET_RE = re.compile(
    r"\b(?:between|from)?\s*₹?\s*(\d+(?:\.\d+)?)(k)?\s*(?:to|and|se|\-)\s*₹?\s*(\d+(?:\.\d+)?)(k)?" + _UNIT_GUARD,
    re.IGNORECASE,
)
_STRICT_MAX_BUDGET_RE = re.compile(
    r"(?:\b(?:less\s+than|below|strictly\s+under|cheaper\s+than)\s*₹?\s*(\d+(?:\.\d+)?)(k)?|₹?\s*(\d+(?:\.\d+)?)(k)?\s+se\s+kam)"
    + _UNIT_GUARD,
    re.IGNORECASE,
)
_INCLUSIVE_MAX_BUDGET_RE = re.compile(
    r"(?:\b(?:under|up\s*to|upto|at\s+most|max|maximum|within)\s*₹?\s*(\d+(?:\.\d+)?)(k)?|₹?\s*(\d+(?:\.\d+)?)(k)?\s*(?:ke\s+andar|k\s+andar|andar|tak|or\s+less))"
    + _UNIT_GUARD,
    re.IGNORECASE,
)
_STRICT_MIN_BUDGET_RE = re.compile(
    r"(?:\b(?:more\s+than|above|over|greater\s+than)\s*₹?\s*(\d+(?:\.\d+)?)(k)?|₹?\s*(\d+(?:\.\d+)?)(k)?\s+se\s+(?:zyada|upar))"
    + _UNIT_GUARD,
    re.IGNORECASE,
)
_INCLUSIVE_MIN_BUDGET_RE = re.compile(
    r"(?:\b(?:at\s+least|min|minimum)\s*₹?\s*(\d+(?:\.\d+)?)(k)?|₹?\s*(\d+(?:\.\d+)?)(k)?\s+or\s+more)"
    + _UNIT_GUARD,
    re.IGNORECASE,
)

# Stock filter vs factual stock lookup question distinction (Section 11)
_FACTUAL_STOCK_LOOKUP_RE = re.compile(
    r"(?:\bstock\s+me\s+hai\b|\bin\s+stock\s*\?|\bis\s+.*\bin\s+stock\b|\bavailable\s+hai\s*(?:kya)?\s*\??$)"
)
_MANDATORY_AVAILABILITY_FILTER_RE = re.compile(
    r"(?:\bjo\s+stock\s+me\s+ho\b|\bin\s+stock\s+(?:only|ones|options|products|items|wale|wali|wala)\b|\bonly\s+in\s+stock\b|\bcurrently\s+available\s+options\b)"
)

# Superlative patterns
_SUPER_CHEAP_RE = re.compile(r"\b(?:sabse\s+sast[ai]|cheapest|lowest\s+price|least\s+expensive|sabse\s+kam\s+price)\b")
_SUPER_EXPENSIVE_RE = re.compile(
    r"\b(?:sabse\s+meh(?:e)?ng[ai]|most\s+expensive|costliest|highest\s+price|sabse\s+zyada\s+price)\b"
)
_SUPER_RATED_RE = re.compile(r"\b(?:highest\s+rated|top\s+rated|best\s+rated|sabse\s+acchi\s+rating)\b")
_SUPER_DISCOUNT_RE = re.compile(r"\b(?:highest\s+discount|biggest\s+discount|sabse\s+zyada\s+discount)\b")

# Bilingual attribute intent cues (identifies which attribute(s) a shopper is asking about, without forcing a filter)
_REQUESTED_ATTRIBUTE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\b(?:water\s+resistant|waterproof|paani\s+me\s+chalega|pani\s+me)\b"), ("water_resistant", "water_resistance_rating")),
    (re.compile(r"\b(?:kitni\s+moti|kitna\s+mota|thickness)\b"), ("thickness_mm",)),
    (re.compile(r"\b(?:shoe\s+compartment)\b"), ("shoe_compartment",)),
    (re.compile(r"\b(?:laptop\s+compartment)\b"), ("laptop_compartment",)),
    (re.compile(r"\b(?:paraben\s+free)\b"), ("paraben_free",)),
    (re.compile(r"\b(?:sulphate\s+free)\b"), ("sulphate_free",)),
    (re.compile(r"\b(?:bpa\s+free)\b"), ("bpa_free",)),
    (re.compile(r"\b(?:dishwasher\s+safe)\b"), ("dishwasher_safe",)),
    (re.compile(r"\b(?:microwave\s+safe)\b"), ("microwave_safe",)),
    (re.compile(r"\b(?:induction\s+compatible|induction\s+pe\s+chalega)\b"), ("induction_compatible",)),
    (re.compile(r"\b(?:bluetooth\s+hai|wireless\s+hai|connectivity)\b"), ("connectivity", "bluetooth_version")),
    (re.compile(r"\b(?:noise\s+cancel(?:lation|ling)?|anc)\b"), ("noise_cancellation",)),
    (re.compile(r"\b(?:warranty)\b"), ("warranty_months",)),
    (re.compile(r"\b(?:ghar\s+pe\s+dho|machine\s+wash|dry\s+clean|wash\s+care)\b"), ("care",)),
    (re.compile(r"\b(?:battery\s+life|backup|runtime)\b"), ("battery_life_hours", "runtime_min")),
    (re.compile(r"\b(?:weight|kitna\s+bhari|wazan)\b"), ("weight_g", "weight_kg")),
)

_SPF_FILTER_RE = re.compile(r"\bspf\s*(\d+)\b", re.IGNORECASE)
_BED_SIZE_RE = re.compile(r"\b(king|queen|single|double)\s*(?:size)?\b", re.IGNORECASE)
_GENDER_RE = re.compile(r"\b(men|women|boys|girls|kids|unisex)\b", re.IGNORECASE)

# Subcategory-aware unit -> attribute key mapping
_UNIT_ATTR_BY_SUBCAT: dict[str, dict[str, tuple[str, ...]]] = {
    "w": {
        "Chargers": ("output_w", "wattage_w"),
        "Bluetooth Speakers": ("output_w", "wattage_w"),
        "Power Banks": ("output_w", "wattage_w"),
        "_default": ("wattage_w", "output_w"),
    },
    "ml": {
        "Water Bottles": ("capacity_ml", "volume_ml"),
        "Shaker Bottles": ("capacity_ml", "volume_ml"),
        "_default": ("volume_ml", "capacity_ml"),
    },
    "l": {"_default": ("capacity_l",)},
    "mah": {"_default": ("capacity_mah",)},
    "mm": {
        "Yoga Mats": ("thickness_mm",),
        "Fans": ("sweep_mm",),
        "Pens": ("tip_mm",),
        "_default": ("thickness_mm", "sweep_mm", "tip_mm"),
    },
    "cm": {
        "Frying Pans": ("diameter_cm",),
        "Kadai & Woks": ("diameter_cm",),
        "Tawa": ("diameter_cm",),
        "Soft Toys": ("height_cm",),
        "Yoga Mats": ("length_cm",),
        "_default": ("diameter_cm", "height_cm", "length_cm"),
    },
    "m": {
        "Wired Earphones": ("cable_length_m",),
        "USB Cables": ("length_m",),
        "Sarees": ("saree_length_m",),
        "Remote Control Cars": ("range_m",),
        "_default": ("length_m", "cable_length_m", "saree_length_m", "range_m"),
    },
    "in": {
        "Laptop Sleeves": ("fits_laptop_upto_in",),
        "Backpacks": ("fits_laptop_upto_in",),
        "_default": ("fits_laptop_upto_in",),
    },
    "ft": {"_default": ("length_ft",)},
    "g": {"_default": ("weight_g",)},
    "kg": {"_default": ("weight_kg",)},
    "pieces": {"_default": ("pieces", "pack_of")},
    "min": {"_default": ("runtime_min",)},
    "hours": {"_default": ("battery_life_hours",)},
    "months": {"_default": ("warranty_months",)},
    "gsm": {"_default": ("gsm",)},
    "tc": {"_default": ("thread_count",)},
    "dpi": {"_default": ("dpi",)},
    "slices": {"_default": ("slices",)},
    "jars": {"_default": ("jars",)},
}


def _to_rupee_int(num_s: str, k_flag: str | None) -> int:
    val = float(num_s) * (1000.0 if k_flag else 1.0)
    return int(round(val))


@dataclass
class ExtractedQuerySignals:
    """Typed constraints, superlatives, requested attributes, and comparison splits extracted from a query."""

    constraints: ProductConstraints
    superlative: SuperlativeSpec | None = None
    requested_attribute_keys: list[str] = field(default_factory=list)
    comparison_branches: list[tuple[str, ProductConstraints]] = field(default_factory=list)


class ConstraintExtractor:
    """Generalizable bilingual constraint extractor mapping normalized queries to typed ProductConstraints."""

    def __init__(self, lexicon: CatalogueLexicon) -> None:
        self._lex = lexicon

    def extract(
        self,
        normalized: NormalizedQuery,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        explicit_constraints: ProductConstraints | None = None,
        explicit_superlative: SuperlativeSpec | None = None,
        detect_comparisons: bool = True,
    ) -> ExtractedQuerySignals:
        q = normalized.normalized_query
        base = explicit_constraints.model_copy(deep=True) if explicit_constraints else ProductConstraints()

        # 1. Requested attribute inspection cues (questions like 'water resistant hai?', 'paraben free?', 'kitni moti?')
        requested_attrs: list[str] = []
        is_boolean_or_attr_question = False
        for rx, keys in _REQUESTED_ATTRIBUTE_PATTERNS:
            if rx.search(q):
                for k in keys:
                    if k not in requested_attrs:
                        requested_attrs.append(k)
                # Distinguish attribute verification questions ("... paraben free?", "... bluetooth hai?") from browse filters
                if "?" in normalized.original_query or re.search(r"\b(?:hai|kya|kitni|kitna|kaise)\b", q):
                    is_boolean_or_attr_question = True

        # 2. Populate identity & taxonomy constraints from unambiguous resolutions if not explicitly overridden
        for ent in resolved_entities:
            if ent.entity_type == "product_id" and base.exact_product_id is None:
                base.exact_product_id = ent.canonical_value
            elif ent.entity_type == "brand" and not ent.is_ambiguous and base.brand is None:
                base.brand = ent.canonical_value
            elif ent.entity_type == "product_line" and base.product_line is None:
                # Only lock product_line as hard constraint when exact/decomposed or unambiguous scoped match
                if not ent.is_ambiguous or len(ent.candidate_values) == 1:
                    base.product_line = ent.canonical_value

        if base.sub_category is None and len(category_gate.matched_sub_categories) == 1:
            # Avoid locking sub_category if unsupported_type was flagged
            if category_gate.status == "recognized_category":
                base.sub_category = category_gate.matched_sub_categories[0]
        elif base.category is None and len(category_gate.matched_categories) == 1 and not category_gate.matched_sub_categories:
            if category_gate.status == "recognized_category":
                base.category = category_gate.matched_categories[0]

        # 3. Pairwise comparison detection (e.g. 'purple ya teal', 'blue or black', '50 ml vs 150 ml')
        colour_entities = [e.canonical_value for e in resolved_entities if e.entity_type == "colour"]
        has_disjunction = bool(re.search(r"\b(?:ya|or|vs|versus|aur)\b", q))
        is_colour_comparison = detect_comparisons and len(colour_entities) >= 2 and has_disjunction

        existing_attr_keys = {ac.key for ac in base.attribute_constraints}

        # 4. Colour constraint (single colour => hard filter; multi-colour comparison => per-branch filters!)
        if len(colour_entities) == 1 and "colour" not in existing_attr_keys:
            base.attribute_constraints.append(
                AttributeConstraint(key="colour", op="eq", value=colour_entities[0], source_span=colour_entities[0])
            )
            existing_attr_keys.add("colour")

        # 5. Material constraint (checks across material, upper_material, sole_material, etc.)
        material_entities = [e.canonical_value for e in resolved_entities if e.entity_type == "material"]
        if len(material_entities) == 1 and "material" not in existing_attr_keys:
            mat_val = material_entities[0]
            base.attribute_constraints.append(
                AttributeConstraint(
                    key="material",
                    op="eq",
                    value=mat_val,
                    alternative_keys=[k for k in MATERIAL_ATTRIBUTE_KEYS if k != "material"],
                    source_span=mat_val,
                )
            )
            existing_attr_keys.add("material")

        # 6. Gender & Bed-size & SPF constraints where unambiguous
        if base.sub_category == "Bedsheets" and "bed_size" not in existing_attr_keys:
            bm = _BED_SIZE_RE.search(q)
            if bm:
                base.attribute_constraints.append(
                    AttributeConstraint(key="bed_size", op="eq", value=bm.group(1).lower(), source_span=bm.group(0))
                )
                existing_attr_keys.add("bed_size")

        if "spf" not in existing_attr_keys:
            sm = _SPF_FILTER_RE.search(q)
            if sm:
                base.attribute_constraints.append(
                    AttributeConstraint(key="spf", op="eq", value=int(sm.group(1)), source_span=sm.group(0))
                )
                existing_attr_keys.add("spf")

        if (
            base.category in ("Apparel", "Footwear")
            or base.sub_category
            in {
                "Kurtas", "Kurtis", "Shirts", "T-Shirts", "Jeans", "Jackets", "Hoodies & Sweatshirts",
                "Track Pants", "Sarees", "Kids Wear", "Running Shoes", "Walking Shoes", "Formal Shoes",
                "Sneakers", "Sandals", "Flip-Flops & Slippers", "Ethnic Footwear", "Kids School Shoes",
            }
        ) and "gender" not in existing_attr_keys:
            gm = _GENDER_RE.search(q)
            if gm:
                gval = gm.group(1).lower()
                # Kids School Shoes use gender='kids'
                base.attribute_constraints.append(
                    AttributeConstraint(key="gender", op="eq", value=gval, source_span=gm.group(0))
                )
                existing_attr_keys.add("gender")

        # 7. Unit-bearing numeric constraints ('65 W', '5.5 L', '6 mm', '100 ml', '100 pieces', '20000 mAh')
        active_sub = base.sub_category or (
            category_gate.matched_sub_categories[0] if len(category_gate.matched_sub_categories) == 1 else "_default"
        )
        for um in normalized.unit_mentions:
            unit_map = _UNIT_ATTR_BY_SUBCAT.get(um.canonical_unit)
            if not unit_map:
                continue
            cand_keys = unit_map.get(active_sub) or unit_map["_default"]
            primary_k = cand_keys[0]
            alt_ks = list(cand_keys[1:])
            if primary_k not in existing_attr_keys:
                base.attribute_constraints.append(
                    AttributeConstraint(
                        key=primary_k,
                        op="eq",
                        value=um.numeric_value,
                        alternative_keys=alt_ks,
                        source_span=um.raw_text,
                    )
                )
                existing_attr_keys.add(primary_k)

        for p_cnt in normalized.pack_counts:
            if "pack_of" not in existing_attr_keys:
                base.attribute_constraints.append(
                    AttributeConstraint(
                        key="pack_of",
                        op="eq",
                        value=p_cnt,
                        alternative_keys=["pieces", "containers"],
                        source_span=f"{p_cnt} pack",
                    )
                )
                existing_attr_keys.add("pack_of")

        # 8. Budget constraints (only if caller didn't explicitly supply min/max/exact price)
        if base.min_price_inr is None and base.max_price_inr is None and base.exact_price_inr is None:
            rm = _RANGE_BUDGET_RE.search(q)
            if rm and ("₹" in rm.group(0) or "price" in q or "budget" in q or "andar" in q or "between" in q):
                lo = _to_rupee_int(rm.group(1), rm.group(2))
                hi = _to_rupee_int(rm.group(3), rm.group(4))
                if 10 <= lo <= hi:
                    base.min_price_inr = lo
                    base.max_price_inr = hi
                    base.min_price_inclusive = True
                    base.max_price_inclusive = True
            else:
                s_max = _STRICT_MAX_BUDGET_RE.search(q)
                i_max = _INCLUSIVE_MAX_BUDGET_RE.search(q)
                if s_max:
                    num_s = s_max.group(1) or s_max.group(3)
                    k_f = s_max.group(2) or s_max.group(4)
                    base.max_price_inr = _to_rupee_int(num_s, k_f)
                    base.max_price_inclusive = False
                elif i_max:
                    num_s = i_max.group(1) or i_max.group(3)
                    k_f = i_max.group(2) or i_max.group(4)
                    base.max_price_inr = _to_rupee_int(num_s, k_f)
                    base.max_price_inclusive = True

                s_min = _STRICT_MIN_BUDGET_RE.search(q)
                i_min = _INCLUSIVE_MIN_BUDGET_RE.search(q)
                if s_min:
                    num_s = s_min.group(1) or s_min.group(3)
                    k_f = s_min.group(2) or s_min.group(4)
                    base.min_price_inr = _to_rupee_int(num_s, k_f)
                    base.min_price_inclusive = False
                elif i_min:
                    num_s = i_min.group(1) or i_min.group(3)
                    k_f = i_min.group(2) or i_min.group(4)
                    base.min_price_inr = _to_rupee_int(num_s, k_f)
                    base.min_price_inclusive = True

        # 9. Mandatory availability filter (NEVER set on factual 'stock me hai?' lookups!)
        if not base.orderable_only and not base.stock_statuses:
            if _MANDATORY_AVAILABILITY_FILTER_RE.search(q) and not _FACTUAL_STOCK_LOOKUP_RE.search(q):
                base.orderable_only = True

        # 10. Superlative detection (note: pairwise comparison 'purple ya teal kaunsa sasta' is a comparison, not a global 1-SKU superlative)
        sup = explicit_superlative
        if sup is None and not is_colour_comparison:
            if _SUPER_CHEAP_RE.search(q):
                sup = SuperlativeSpec(kind="cheapest")
            elif _SUPER_EXPENSIVE_RE.search(q):
                sup = SuperlativeSpec(kind="most_expensive")
            elif _SUPER_RATED_RE.search(q):
                sup = SuperlativeSpec(kind="highest_rated")
            elif _SUPER_DISCOUNT_RE.search(q):
                sup = SuperlativeSpec(kind="highest_discount")

        # 11. Build independent comparison branches if comparison detected
        comparison_branches: list[tuple[str, ProductConstraints]] = []
        if is_colour_comparison:
            for col in dict.fromkeys(colour_entities):
                branch_c = base.model_copy(deep=True)
                branch_c.attribute_constraints = [
                    ac for ac in branch_c.attribute_constraints if ac.key != "colour"
                ] + [AttributeConstraint(key="colour", op="eq", value=col, source_span=col)]
                comparison_branches.append((f"colour={col}", branch_c))

        _ = is_boolean_or_attr_question  # reserved signal for Phase 3 decision engine
        return ExtractedQuerySignals(
            constraints=base,
            superlative=sup,
            requested_attribute_keys=requested_attrs,
            comparison_branches=comparison_branches,
        )


def _build_single_attr_sql(key: str, op: str, value: Any) -> tuple[str, list[Any]]:
    """Build parameterized EXISTS / NOT EXISTS predicate for one structured attribute key."""
    if op == "exists":
        return (
            "EXISTS (SELECT 1 FROM product_attributes pa "
            "WHERE pa.product_id = p.product_id AND pa.attr_key = ? AND pa.value_type != 'null')",
            [key],
        )
    if op == "missing":
        return (
            "NOT EXISTS (SELECT 1 FROM product_attributes pa "
            "WHERE pa.product_id = p.product_id AND pa.attr_key = ?)",
            [key],
        )
    if op == "contains":
        if not isinstance(value, str):
            raise InvalidFilterError(f"List 'contains' requires a string value for {key!r}.")
        return (
            "EXISTS (SELECT 1 FROM product_attribute_items pai "
            "WHERE pai.product_id = p.product_id AND pai.attr_key = ? AND pai.str_value_lower = ?)",
            [key, value.strip().lower()],
        )
    if op == "eq":
        if value is None:
            return (
                "EXISTS (SELECT 1 FROM product_attributes pa "
                "WHERE pa.product_id = p.product_id AND pa.attr_key = ? AND pa.value_type = 'null')",
                [key],
            )
        if isinstance(value, bool):
            return (
                "EXISTS (SELECT 1 FROM product_attributes pa "
                "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                "AND pa.value_type = 'bool' AND pa.bool_value = ?)",
                [key, 1 if value else 0],
            )
        if isinstance(value, (int, float)):
            return (
                "EXISTS (SELECT 1 FROM product_attributes pa "
                "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                "AND pa.value_type IN ('int', 'float') AND ABS(pa.float_value - ?) <= 1e-9)",
                [key, float(value)],
            )
        if isinstance(value, str):
            v_low = value.strip().lower()
            return (
                "("
                "EXISTS (SELECT 1 FROM product_attributes pa "
                "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                "AND pa.value_type = 'str' AND pa.str_value_lower = ?) "
                "OR EXISTS (SELECT 1 FROM product_attribute_items pai "
                "WHERE pai.product_id = p.product_id AND pai.attr_key = ? "
                "AND pai.str_value_lower = ?)"
                ")",
                [key, v_low, key, v_low],
            )
        raise InvalidFilterError(f"Unsupported attribute equality value {value!r} for {key!r}.")

    if op in ("gt", "gte", "lt", "lte"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidFilterError(f"Operator {op!r} on {key!r} requires a numeric value.")
        sql_op = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}[op]
        return (
            f"EXISTS (SELECT 1 FROM product_attributes pa "
            f"WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
            f"AND pa.value_type IN ('int', 'float') AND pa.float_value {sql_op} ?)",
            [key, float(value)],
        )

    raise InvalidFilterError(f"Unsupported attribute operator {op!r}.")


class ConstraintEvaluator:
    """Executes mandatory ProductConstraints against SQLite and verifies hydrated records."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get_eligible_product_ids(self, constraints: ProductConstraints) -> list[str]:
        """Return all product_ids satisfying every mandatory constraint (ordered deterministically)."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []

        if constraints.exact_product_id is not None:
            clauses.append("p.product_id = ?")
            params.append(constraints.exact_product_id.strip())

        if constraints.exact_title is not None:
            clauses.append("p.title_lower = ?")
            params.append(constraints.exact_title.strip().lower())

        if constraints.category is not None:
            clauses.append("p.category_lower = ?")
            params.append(constraints.category.strip().lower())

        if constraints.sub_category is not None:
            clauses.append("p.sub_category_lower = ?")
            params.append(constraints.sub_category.strip().lower())

        if constraints.sub_categories:
            placeholders = ", ".join("?" for _ in constraints.sub_categories)
            clauses.append(f"p.sub_category_lower IN ({placeholders})")
            params.extend(sc.strip().lower() for sc in constraints.sub_categories)

        if constraints.brand is not None:
            clauses.append("p.brand_lower = ?")
            params.append(constraints.brand.strip().lower())

        if constraints.product_line is not None:
            pl_low = constraints.product_line.strip().lower()
            clauses.append("(p.product_line_lower = ? OR p.base_product_line_lower = ?)")
            params.extend([pl_low, pl_low])

        if constraints.exact_price_inr is not None:
            clauses.append("p.price_inr = ?")
            params.append(int(constraints.exact_price_inr))

        if constraints.min_price_inr is not None and constraints.max_price_inr is not None:
            if constraints.min_price_inr > constraints.max_price_inr:
                raise InvalidFilterError(
                    f"min_price_inr ({constraints.min_price_inr}) > max_price_inr ({constraints.max_price_inr})."
                )
            if constraints.min_price_inr == constraints.max_price_inr and (
                not constraints.min_price_inclusive or not constraints.max_price_inclusive
            ):
                raise InvalidFilterError("Equal min_price_inr and max_price_inr requires inclusive bounds.")

        if constraints.min_price_inr is not None:
            op = ">=" if constraints.min_price_inclusive else ">"
            clauses.append(f"p.price_inr {op} ?")
            params.append(int(constraints.min_price_inr))

        if constraints.max_price_inr is not None:
            op = "<=" if constraints.max_price_inclusive else "<"
            clauses.append(f"p.price_inr {op} ?")
            params.append(int(constraints.max_price_inr))

        if constraints.orderable_only:
            clauses.append("p.stock_status IN ('in_stock', 'low_stock')")

        if constraints.stock_statuses:
            placeholders = ", ".join("?" for _ in constraints.stock_statuses)
            clauses.append(f"p.stock_status IN ({placeholders})")
            params.extend(s.value if isinstance(s, StockStatus) else str(s) for s in constraints.stock_statuses)

        if constraints.min_rating is not None and constraints.max_rating is not None:
            if constraints.min_rating > constraints.max_rating:
                raise InvalidFilterError("min_rating cannot exceed max_rating.")
        if constraints.min_rating is not None:
            clauses.append("(p.rating IS NOT NULL AND p.rating >= ?)")
            params.append(float(constraints.min_rating))
        if constraints.max_rating is not None:
            clauses.append("(p.rating IS NOT NULL AND p.rating <= ?)")
            params.append(float(constraints.max_rating))

        for ac in constraints.attribute_constraints:
            all_keys = [ac.key] + [k for k in ac.alternative_keys if k != ac.key]
            if len(all_keys) == 1 or ac.op == "missing":
                sub_sql, sub_params = _build_single_attr_sql(ac.key, ac.op, ac.value)
                clauses.append(sub_sql)
                params.extend(sub_params)
            else:
                or_parts: list[str] = []
                or_params: list[Any] = []
                for k_opt in all_keys:
                    s_sql, s_par = _build_single_attr_sql(k_opt, ac.op, ac.value)
                    or_parts.append(s_sql)
                    or_params.extend(s_par)
                clauses.append("(" + " OR ".join(or_parts) + ")")
                params.extend(or_params)

        where_sql = " AND ".join(clauses)
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                f"SELECT p.product_id FROM products p WHERE {where_sql} ORDER BY p.product_id ASC",
                tuple(params),
            ).fetchall()
        return [r["product_id"] for r in rows]

    @staticmethod
    def verify_product(product: ProductOut, constraints: ProductConstraints) -> ConstraintValidationResult:
        """Double-check hydrated ProductOut against every mandatory constraint (defense in depth)."""
        checked: list[str] = []
        failed: list[str] = []

        if constraints.exact_product_id is not None:
            checked.append("exact_product_id")
            if product.product_id != constraints.exact_product_id:
                failed.append("exact_product_id")

        if constraints.exact_title is not None:
            checked.append("exact_title")
            if product.title.strip().lower() != constraints.exact_title.strip().lower():
                failed.append("exact_title")

        if constraints.category is not None:
            checked.append("category")
            if product.category.strip().lower() != constraints.category.strip().lower():
                failed.append("category")

        if constraints.sub_category is not None:
            checked.append("sub_category")
            if product.sub_category.strip().lower() != constraints.sub_category.strip().lower():
                failed.append("sub_category")

        if constraints.sub_categories:
            checked.append("sub_categories")
            allowed_subs = {sc.strip().lower() for sc in constraints.sub_categories}
            if product.sub_category.strip().lower() not in allowed_subs:
                failed.append("sub_categories")

        if constraints.brand is not None:
            checked.append("brand")
            if product.brand.strip().lower() != constraints.brand.strip().lower():
                failed.append("brand")

        if constraints.product_line is not None:
            checked.append("product_line")
            pl = (product.product_line or "").strip().lower()
            base_pl = pl.split()[0] if pl else ""
            target_pl = constraints.product_line.strip().lower()
            if target_pl not in (pl, base_pl):
                failed.append("product_line")

        if constraints.exact_price_inr is not None:
            checked.append("exact_price_inr")
            if product.price_inr != constraints.exact_price_inr:
                failed.append("exact_price_inr")

        if constraints.min_price_inr is not None:
            checked.append("min_price_inr")
            ok = (
                product.price_inr >= constraints.min_price_inr
                if constraints.min_price_inclusive
                else product.price_inr > constraints.min_price_inr
            )
            if not ok:
                failed.append("min_price_inr")

        if constraints.max_price_inr is not None:
            checked.append("max_price_inr")
            ok = (
                product.price_inr <= constraints.max_price_inr
                if constraints.max_price_inclusive
                else product.price_inr < constraints.max_price_inr
            )
            if not ok:
                failed.append("max_price_inr")

        if constraints.orderable_only:
            checked.append("orderable_only")
            if not product.is_orderable:
                failed.append("orderable_only")

        if constraints.stock_statuses:
            checked.append("stock_statuses")
            allowed = {s.value if isinstance(s, StockStatus) else str(s) for s in constraints.stock_statuses}
            if product.stock_status.value not in allowed:
                failed.append("stock_statuses")

        if constraints.min_rating is not None:
            checked.append("min_rating")
            if product.rating is None or product.rating < constraints.min_rating:
                failed.append("min_rating")

        if constraints.max_rating is not None:
            checked.append("max_rating")
            if product.rating is None or product.rating > constraints.max_rating:
                failed.append("max_rating")

        for ac in constraints.attribute_constraints:
            label = f"attr:{ac.key}:{ac.op}"
            checked.append(label)
            keys_to_try = [ac.key] + [k for k in ac.alternative_keys if k != ac.key]
            if not any(_check_python_attr(product.attributes, k_try, ac.op, ac.value) for k_try in keys_to_try):
                failed.append(label)

        return ConstraintValidationResult(
            passed=(len(failed) == 0),
            checked_constraints=checked,
            failed_constraints=failed,
        )


def _check_python_attr(attrs: dict[str, Any], key: str, op: str, expected: Any) -> bool:
    present = key in attrs
    actual = attrs.get(key)
    if op == "missing":
        return not present
    if op == "exists":
        return present and actual is not None
    if not present:
        return False
    if op == "contains":
        if not isinstance(actual, list) or not isinstance(expected, str):
            return False
        exp_low = expected.strip().lower()
        return any(isinstance(el, str) and el.strip().lower() == exp_low for el in actual)
    if op == "eq":
        if expected is None:
            return actual is None
        if isinstance(expected, bool):
            return isinstance(actual, bool) and actual is expected
        if isinstance(expected, (int, float)):
            return (
                isinstance(actual, (int, float))
                and not isinstance(actual, bool)
                and math.isclose(float(actual), float(expected), abs_tol=1e-9)
            )
        if isinstance(expected, str):
            exp_low = expected.strip().lower()
            if isinstance(actual, str):
                return actual.strip().lower() == exp_low
            if isinstance(actual, list):
                return any(isinstance(el, str) and el.strip().lower() == exp_low for el in actual)
            return False
        return False
    if op in ("gt", "gte", "lt", "lte"):
        if (
            isinstance(actual, bool)
            or not isinstance(actual, (int, float))
            or isinstance(expected, bool)
            or not isinstance(expected, (int, float))
        ):
            return False
        av, ev = float(actual), float(expected)
        if op == "gt":
            return av > ev
        if op == "gte":
            return av >= ev
        if op == "lt":
            return av < ev
        return av <= ev
    return False
