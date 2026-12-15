"""SuperlativeParser mapping bilingual superlative expressions to authoritative fields."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.intelligence.attribute_registry import AttributeRegistry
from app.retrieval.contracts import SuperlativeSpec

_CHEAPEST_RE = re.compile(
    r"(?:(?<!not\s)\b(?:cheap|affordable|budget[\s\-]?friendly|inexpensive|economical)\b(?!\s+quality)|"
    r"\b(?:cheapest|lowest\s+price|least\s+expensive|most\s+affordable|sabse\s+sast[aei]|sabse\s+kam\s+(?:price|daam|rate))\b|"
    r"\b(?:sast[aei]\s+wal[aei]\s+(?:dikhao|chahiye)|(?:dikhao|show|find)\s+[\w\s\-]*\bsast[aei]\s+wal[aei])\b)",
    re.IGNORECASE,
)
_COSTLIEST_RE = re.compile(
    r"\b(?:most\s+expensive|costliest|highest\s+price|sabse\s+meh(?:e)?ng[aei]|sabse\s+zyada\s+(?:price|daam|rate))\b",
    re.IGNORECASE,
)
_HIGHEST_RATED_RE = re.compile(
    r"\b(?:highest\s+rated|top\s+rated|best\s+rated|sabse\s+acch[ai]\s+rating|highest\s+rating)\b",
    re.IGNORECASE,
)
_HIGHEST_DISCOUNT_RE = re.compile(
    r"\b(?:highest\s+discount|biggest\s+discount|maximum\s+discount|sabse\s+zyada\s+(?:discount|chhoot|off))\b",
    re.IGNORECASE,
)

# Attribute-backed superlatives: (pattern, direction 'largest'|'smallest', candidate_keys)
_ATTR_SUPERLATIVES: tuple[tuple[re.Pattern[str], str, tuple[str, ...]], ...] = (
    (
        re.compile(r"\b(?:highest\s+capacity|maximum\s+capacity|largest\s+capacity|sabse\s+zyada\s+capacity)\b", re.IGNORECASE),
        "largest_attribute",
        ("capacity_l", "capacity_mah", "capacity_ml", "volume_ml"),
    ),
    (
        re.compile(r"\b(?:smallest\s+capacity|lowest\s+capacity|sabse\s+kam\s+capacity)\b", re.IGNORECASE),
        "smallest_attribute",
        ("capacity_l", "capacity_mah", "capacity_ml", "volume_ml"),
    ),
    (
        re.compile(r"\b(?:lightest|lowest\s+weight|least\s+heavy|sabse\s+halk[aei]|sabse\s+kam\s+wazan)\b", re.IGNORECASE),
        "smallest_attribute",
        ("weight_g", "weight_kg"),
    ),
    (
        re.compile(r"\b(?:heaviest|highest\s+weight|sabse\s+bha?ari|sabse\s+zyada\s+wazan)\b", re.IGNORECASE),
        "largest_attribute",
        ("weight_kg", "weight_g"),
    ),
    (
        re.compile(r"\b(?:thickest|sabse\s+mot[aei])\b", re.IGNORECASE),
        "largest_attribute",
        ("thickness_mm",),
    ),
    (
        re.compile(r"\b(?:thinnest|slimmest|sabse\s+patl[aei])\b", re.IGNORECASE),
        "smallest_attribute",
        ("thickness_mm",),
    ),
    (
        re.compile(r"\b(?:most\s+powerful|highest\s+wattage|sabse\s+zyada\s+watt)\b", re.IGNORECASE),
        "largest_attribute",
        ("wattage_w", "output_w"),
    ),
    (
        re.compile(r"\b(?:longest\s+battery|best\s+battery\s+life|sabse\s+zyada\s+battery)\b", re.IGNORECASE),
        "largest_attribute",
        ("battery_life_hours", "runtime_min", "capacity_mah"),
    ),
    (
        re.compile(r"\b(?:longest\s+warranty|maximum\s+warranty|sabse\s+zyada\s+warranty)\b", re.IGNORECASE),
        "largest_attribute",
        ("warranty_months",),
    ),
    (
        re.compile(r"\b(?:largest|biggest|sabse\s+bad[aei])\b", re.IGNORECASE),
        "largest_attribute",
        ("capacity_l", "diameter_cm", "height_cm", "fits_laptop_upto_in", "sweep_mm", "pieces", "volume_ml", "capacity_ml"),
    ),
    (
        re.compile(r"\b(?:smallest|sabse\s+chot[aei])\b", re.IGNORECASE),
        "smallest_attribute",
        ("capacity_l", "diameter_cm", "height_cm", "fits_laptop_upto_in", "sweep_mm", "pieces", "volume_ml", "capacity_ml"),
    ),
)


_UNMAPPED_SUPERLATIVE_RE = re.compile(
    r"\b(?:most\s+(?:popular|stylish|comfortable|famous|trending|loved|fashionable)|best[\s\-]?selling|sabse\s+(?:popular|famous|trendy|stylish))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SuperlativeParseOutcome:
    """Superlative specification plus unsupported/ambiguous superlative signal."""

    spec: SuperlativeSpec | None = None
    unmapped_cue: str | None = None


class SuperlativeParser:
    """Detects superlative queries without inventing rankings for unsupported attributes."""

    def __init__(self, registry: AttributeRegistry) -> None:
        self._reg = registry

    def parse(
        self,
        normalized_query: str,
        *,
        is_comparison: bool,
        category: str | None = None,
        sub_category: str | None = None,
    ) -> SuperlativeParseOutcome:
        if not normalized_query or is_comparison:
            return SuperlativeParseOutcome()

        if _CHEAPEST_RE.search(normalized_query):
            return SuperlativeParseOutcome(spec=SuperlativeSpec(kind="cheapest"))
        if _COSTLIEST_RE.search(normalized_query):
            return SuperlativeParseOutcome(spec=SuperlativeSpec(kind="most_expensive"))
        if _HIGHEST_RATED_RE.search(normalized_query):
            return SuperlativeParseOutcome(spec=SuperlativeSpec(kind="highest_rated"))
        if _HIGHEST_DISCOUNT_RE.search(normalized_query):
            return SuperlativeParseOutcome(spec=SuperlativeSpec(kind="highest_discount"))

        for rx, kind_name, cand_keys in _ATTR_SUPERLATIVES:
            match = rx.search(normalized_query)
            if not match:
                continue
            chosen = self._reg.select_for_taxonomy(
                list(cand_keys),
                category=category,
                sub_category=sub_category,
            )
            # Verify chosen attribute actually exists in the target sub_category/category if specified
            valid_chosen = []
            for k in chosen:
                spec = self._reg.get(k)
                if spec is None:
                    continue
                if sub_category and sub_category not in spec.applicable_sub_categories:
                    continue
                if category and not sub_category and category not in spec.applicable_categories:
                    continue
                valid_chosen.append(k)

            if not valid_chosen:
                return SuperlativeParseOutcome(spec=None, unmapped_cue=match.group(0))

            return SuperlativeParseOutcome(
                spec=SuperlativeSpec(
                    kind=kind_name,  # type: ignore[arg-type]
                    attribute_key=valid_chosen[0],
                )
            )

        um_match = _UNMAPPED_SUPERLATIVE_RE.search(normalized_query)
        if um_match:
            return SuperlativeParseOutcome(spec=None, unmapped_cue=um_match.group(0))

        return SuperlativeParseOutcome()
