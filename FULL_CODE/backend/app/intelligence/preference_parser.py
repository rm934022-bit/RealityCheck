"""Soft preference and disjunctive alternative constraint parser."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.intelligence.contracts import (
    AlternativeConstraintGroup,
    RequirementStrength,
    SoftPreference,
)
from app.intelligence.expression_lexicon import EXPRESSION_GROUPS
from app.retrieval.lexicon import CatalogueLexicon

_SUBJECTIVE_ADJECTIVES: tuple[str, ...] = (
    "comfortable",
    "comfy",
    "stylish",
    "trendy",
    "aesthetic",
    "classy",
    "premium",
    "durable",
    "sturdy",
    "cute",
    "elegant",
    "modern",
    "breathable",
)

_EXPLICIT_PREFER_RE = re.compile(
    r"\b(?:prefer|preferably|ideally|if\s+possible|ho\s+sake\s+toh)\s+([a-z]+(?:\s+blend|\s+leather|\s+steel)?)\b",
    re.IGNORECASE,
)

# Disjunctive value pair: e.g. "black or blue", "navy ya grey", "cotton or polyester"
_DISJUNCTION_PAIR_RE = re.compile(
    r"\b([a-z]+(?:\s+blend)?)\s+(?:or|ya)\s+([a-z]+(?:\s+blend)?)\b",
    re.IGNORECASE,
)


@dataclass
class PreferenceParseResult:
    """Soft preferences, subjective qualities, and non-comparison alternative value groups."""

    soft_preferences: list[SoftPreference] = field(default_factory=list)
    alternatives: list[AlternativeConstraintGroup] = field(default_factory=list)
    has_explicit_mandatory_marker: bool = False


class PreferenceParser:
    """Separates soft preferences and disjunctive acceptable values from mandatory constraints."""

    def __init__(self, lexicon: CatalogueLexicon) -> None:
        self._lex = lexicon

    def parse(
        self,
        normalized_query: str,
        *,
        is_comparison_query: bool,
    ) -> PreferenceParseResult:
        if not normalized_query:
            return PreferenceParseResult()

        soft_prefs: list[SoftPreference] = []
        alternatives: list[AlternativeConstraintGroup] = []
        mandatory_marked = EXPRESSION_GROUPS["mandatory_marker"].has_match(normalized_query)

        # 1. Explicit verifiable soft preferences ("prefer cotton", "preferably blue")
        for pm in _EXPLICIT_PREFER_RE.finditer(normalized_query):
            val_low = pm.group(1).strip().lower()
            if val_low in self._lex.colour_lower_map:
                soft_prefs.append(
                    SoftPreference(
                        dimension="colour",
                        preferred_value=self._lex.colour_lower_map[val_low],
                        strength=RequirementStrength.PREFERRED,
                        is_verifiable_field=True,
                        source_span=pm.group(0),
                    )
                )
            elif val_low in self._lex.material_lower_map:
                soft_prefs.append(
                    SoftPreference(
                        dimension="material",
                        preferred_value=self._lex.material_lower_map[val_low],
                        strength=RequirementStrength.PREFERRED,
                        is_verifiable_field=True,
                        source_span=pm.group(0),
                    )
                )
            elif val_low in self._lex.brand_alias_map:
                soft_prefs.append(
                    SoftPreference(
                        dimension="brand",
                        preferred_value=self._lex.brand_alias_map[val_low],
                        strength=RequirementStrength.PREFERRED,
                        is_verifiable_field=True,
                        source_span=pm.group(0),
                    )
                )

        # 2. Subjective ungrounded preferences ("something comfortable", "stylish jacket") — NEVER turned into facts
        for adj in _SUBJECTIVE_ADJECTIVES:
            if re.search(rf"\b{re.escape(adj)}\b", normalized_query):
                soft_prefs.append(
                    SoftPreference(
                        dimension="subjective_quality",
                        preferred_value=adj,
                        strength=RequirementStrength.PREFERRED,
                        is_verifiable_field=False,
                        source_span=adj,
                    )
                )

        # 3. Disjunctive acceptable alternatives ("show black or blue backpacks") when NOT an actual comparison
        if not is_comparison_query:
            for dm in _DISJUNCTION_PAIR_RE.finditer(normalized_query):
                left, right = dm.group(1).lower(), dm.group(2).lower()
                if left in self._lex.colour_lower_map and right in self._lex.colour_lower_map and left != right:
                    alternatives.append(
                        AlternativeConstraintGroup(
                            field="colour",
                            acceptable_values=[
                                self._lex.colour_lower_map[left],
                                self._lex.colour_lower_map[right],
                            ],
                            source_span=dm.group(0),
                        )
                    )
                elif left in self._lex.material_lower_map and right in self._lex.material_lower_map and left != right:
                    alternatives.append(
                        AlternativeConstraintGroup(
                            field="material",
                            acceptable_values=[
                                self._lex.material_lower_map[left],
                                self._lex.material_lower_map[right],
                            ],
                            source_span=dm.group(0),
                        )
                    )
                elif left in self._lex.brand_alias_map and right in self._lex.brand_alias_map and left != right:
                    alternatives.append(
                        AlternativeConstraintGroup(
                            field="brand",
                            acceptable_values=[
                                self._lex.brand_alias_map[left],
                                self._lex.brand_alias_map[right],
                            ],
                            source_span=dm.group(0),
                        )
                    )

        return PreferenceParseResult(
            soft_preferences=soft_prefs,
            alternatives=alternatives,
            has_explicit_mandatory_marker=mandatory_marked,
        )
