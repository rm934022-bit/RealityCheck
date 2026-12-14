"""Negation and exclusion parser separating negated requirements from verification questions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.intelligence.attribute_registry import AttributeRegistry
from app.intelligence.contracts import ExclusionConstraint
from app.retrieval.lexicon import CatalogueLexicon

# Lexical compounds containing 'free', 'non', or 'no' that are POSITIVE attribute names, NOT exclusions
_NON_EXCLUSION_COMPOUNDS: tuple[str, ...] = (
    "paraben free",
    "sulphate free",
    "sulfate free",
    "bpa free",
    "non-stick",
    "non stick",
    "non-sticky",
    "non sticky",
    "non-toxic",
    "non toxic",
    "no restocking fee",
    "no cost emi",
    "no-cost emi",
    "free delivery",
    "free shipping",
    "free return",
    "free returns",
)

# Factual polar negative questions ("isn't this cotton?", "kya ye waterproof nahi hai?") -> verification question, NOT filter exclusion
_NEGATED_VERIFICATION_Q_RE = re.compile(
    r"(?:^\s*(?:isn't|isnt|aren't|doesn't|doesnt|kya)\b.*\?|\b(?:hai\s+ya\s+nahi|hai\s+ki\s+nahi)\b)",
    re.IGNORECASE,
)

# English prefix negations: "not black", "no leather", "without hood", "excluding Threadcraft", "except SKU-..."
_PREFIX_NEG_RE = re.compile(
    r"\b(not|no|without|except|excluding|other\s+than|apart\s+from|bina)\s+([a-z0-9\-]+(?:\s+[a-z0-9\-]+)?)",
    re.IGNORECASE,
)

# Hinglish postfix negations: "black nahi", "leather wala nahi", "pink mat dikhana", "SKU-123 chhod ke"
_POSTFIX_NEG_RE = re.compile(
    r"\b([a-z0-9\-]+(?:\s+blend|\s+leather|\s+steel)?)\s+(?:wala\s+|wali\s+|wale\s+)?(?:nahi|nahin|mat\s+dikha(?:o|na)?|chhod\s+ke)\b",
    re.IGNORECASE,
)

_SKU_EXACT_RE = re.compile(r"^SKU-[A-Z0-9]{6,12}$", re.IGNORECASE)


@dataclass
class NegationParseResult:
    """Extracted exclusion constraints plus scope-uncertainty flags."""

    exclusions: list[ExclusionConstraint] = field(default_factory=list)
    is_negated_question: bool = False
    uncertain_negation_spans: list[str] = field(default_factory=list)


class NegationParser:
    """Extracts conservative attribute/entity exclusions without stripping positive '-free' compounds."""

    def __init__(self, lexicon: CatalogueLexicon, attribute_registry: AttributeRegistry) -> None:
        self._lex = lexicon
        self._reg = attribute_registry

    def parse(self, raw_query: str, normalized_query: str) -> NegationParseResult:
        if not normalized_query:
            return NegationParseResult()

        # Check if query is a factual verification question ("isn't this waterproof?", "cotton hai ya nahi?")
        if _NEGATED_VERIFICATION_Q_RE.search(raw_query) and not re.search(
            r"\b(?:show|dikhao|dikhana|find|list|options|chahiye)\b", normalized_query
        ):
            return NegationParseResult(is_negated_question=True)

        scrubbed = normalized_query
        for comp in _NON_EXCLUSION_COMPOUNDS:
            scrubbed = scrubbed.replace(comp, " ")

        exclusions: list[ExclusionConstraint] = []
        uncertain_spans: list[str] = []
        seen_pairs: set[tuple[str, str]] = set()

        def _try_resolve_target(target_phrase: str, raw_span: str) -> bool:
            tokens = target_phrase.strip().split()
            if not tokens:
                return False

            # Try 2-word phrase first (e.g. 'cotton blend', 'synthetic leather', 'shoe compartment'), then 1-word
            candidates = [" ".join(tokens[:2]), tokens[0]] if len(tokens) >= 2 else [tokens[0]]
            for cand in candidates:
                c_low = cand.lower()
                if c_low in ("this", "that", "one", "ye", "yeh", "isko", "isse"):
                    if ("context_item", c_low) not in seen_pairs:
                        seen_pairs.add(("context_item", c_low))
                        exclusions.append(
                            ExclusionConstraint(
                                field="context_product",
                                excluded_value=c_low,
                                source_span=raw_span,
                            )
                        )
                    return True

                if _SKU_EXACT_RE.match(cand):
                    sku_up = cand.upper()
                    if ("product_id", sku_up) not in seen_pairs:
                        seen_pairs.add(("product_id", sku_up))
                        exclusions.append(
                            ExclusionConstraint(
                                field="product_id",
                                excluded_value=sku_up,
                                source_span=raw_span,
                            )
                        )
                    return True

                if c_low in self._lex.colour_lower_map:
                    col = self._lex.colour_lower_map[c_low]
                    if ("colour", col) not in seen_pairs:
                        seen_pairs.add(("colour", col))
                        exclusions.append(
                            ExclusionConstraint(field="colour", excluded_value=col, source_span=raw_span)
                        )
                    return True

                if c_low in self._lex.material_lower_map:
                    mat = self._lex.material_lower_map[c_low]
                    if ("material", mat) not in seen_pairs:
                        seen_pairs.add(("material", mat))
                        exclusions.append(
                            ExclusionConstraint(field="material", excluded_value=mat, source_span=raw_span)
                        )
                    return True

                if c_low in self._lex.brand_alias_map:
                    brand = self._lex.brand_alias_map[c_low]
                    if ("brand", brand) not in seen_pairs:
                        seen_pairs.add(("brand", brand))
                        exclusions.append(
                            ExclusionConstraint(field="brand", excluded_value=brand, source_span=raw_span)
                        )
                    return True

                # Check boolean / feature attributes ("without hood" -> hooded=False, "bina mic" -> has_mic=False, "without fragrance" -> fragrance_family)
                feature_map = {
                    "hood": ("hooded", True),
                    "mic": ("has_mic", True),
                    "microphone": ("has_mic", True),
                    "lid": ("lid_included", True),
                    "blouse": ("blouse_piece", True),
                    "lace": ("closure", "lace-up"),
                    "laces": ("closure", "lace-up"),
                    "fragrance": ("fragrance_family", "any_fragrance"),
                    "perfume": ("fragrance_family", "any_fragrance"),
                    "warranty": ("warranty_months", "any_warranty"),
                }
                if c_low in feature_map:
                    fk, fval = feature_map[c_low]
                    if (fk, str(fval)) not in seen_pairs:
                        seen_pairs.add((fk, str(fval)))
                        exclusions.append(
                            ExclusionConstraint(field=fk, excluded_value=fval, source_span=raw_span)
                        )
                    return True

            return False

        for pm in _PREFIX_NEG_RE.finditer(scrubbed):
            full_span = pm.group(0).strip()
            target = pm.group(2).strip()
            if not _try_resolve_target(target, full_span):
                # Ignore conversational non-filter negations like "no problem" or "not sure"
                if not target.startswith(("sure", "problem", "issue", "idea")):
                    uncertain_spans.append(full_span)

        for hm in _POSTFIX_NEG_RE.finditer(scrubbed):
            full_span = hm.group(0).strip()
            target = hm.group(1).strip()
            if target in ("stock", "available", "return", "cancel", "warranty", "emi", "cod"):
                continue
            if not _try_resolve_target(target, full_span):
                uncertain_spans.append(full_span)

        return NegationParseResult(
            exclusions=exclusions,
            is_negated_question=False,
            uncertain_negation_spans=uncertain_spans,
        )
