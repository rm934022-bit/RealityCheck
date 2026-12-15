"""Reusable QueryNormalizer handling Unicode, CamelCase, units, spellings, and negations."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# CamelCase boundaries without breaking uppercase acronyms letter-by-letter (e.g. USB, PVC, TPE, LED, STEM, ISI)
_CAMEL_LOWER_TO_UPPER = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_ACRONYM_TO_WORD = re.compile(r"([A-Z]+)([A-Z][a-z])")

# SKU pattern (e.g. SKU-LIF2LAV2) — preserved intact before general hyphen normalization
_SKU_RE = re.compile(r"\bSKU-[A-Z0-9]{6,12}\b", re.IGNORECASE)

# Explicit negations that must NEVER be removed by stopword filtering
NEGATION_TOKENS: frozenset[str] = frozenset(
    {"no", "not", "without", "non", "never", "neither", "nor", "nahi", "nahin", "na", "bina", "mat", "free"}
)

# Conversational filler words (excluding negations, numbers, units, and product/attribute terms)
CONVERSATIONAL_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "be", "of", "for", "to", "in", "on",
        "me", "mein", "se", "ka", "ki", "ke", "ko", "pe", "par", "hai", "h", "hain", "ho",
        "hoga", "hogi", "kya", "kitne", "kitna", "kitni", "kaunsa", "kaunsi", "konsa", "konsi",
        "wala", "wali", "wale", "batao", "bata", "do", "pls", "please", "plz", "hi", "hello",
        "aur", "and", "with", "i", "my", "mujhe", "humko", "chahiye", "milega", "milegi",
        "milta", "milti", "milte", "kar", "kare", "karu", "sakte", "sakti", "sakta", "abhi",
        "ok", "toh", "bhi", "jo", "ye", "yeh", "woh", "wo", "inme", "isme", "what", "which",
        "how", "much", "does", "can", "you", "have", "any", "show", "dikhao", "dikha",
    }
)

# General spelling & joined/hyphenated lexical variants (domain-wide, not question-specific)
_PHRASE_SYNONYMS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bt[\s\-]?shirts?\b"), "t-shirt"),
    (re.compile(r"\bface[\s\-]?wash(?:es)?\b"), "face wash"),
    (re.compile(r"\bpower[\s\-]?banks?\b"), "power bank"),
    (re.compile(r"\bbed[\s\-]?sheets?\b"), "bedsheet"),
    (re.compile(r"\bhair[\s\-]?dryers?\b"), "hair dryer"),
    (re.compile(r"\bhair[\s\-]?straighteners?\b"), "hair straightener"),
    (re.compile(r"\bhair[\s\-]?oils?\b"), "hair oil"),
    (re.compile(r"\blunch[\s\-]?box(?:es)?\b"), "lunch box"),
    (re.compile(r"\bwater[\s\-]?bottles?\b"), "water bottle"),
    (re.compile(r"\bair[\s\-]?fryers?\b"), "air fryer"),
    (re.compile(r"\bhand[\s\-]?blenders?\b"), "hand blender"),
    (re.compile(r"\bmixer[\s\-]?grinders?\b"), "mixer grinder"),
    (re.compile(r"\broom[\s\-]?heaters?\b"), "room heater"),
    (re.compile(r"\bsandwich[\s\-]?makers?\b"), "sandwich maker"),
    (re.compile(r"\bskipping[\s\-]?ropes?\b"), "skipping rope"),
    (re.compile(r"\bresistance[\s\-]?bands?\b"), "resistance band"),
    (re.compile(r"\bgym[\s\-]?gloves?\b"), "gym gloves"),
    (re.compile(r"\byoga[\s\-]?mats?\b"), "yoga mat"),
    (re.compile(r"\blip[\s\-]?balms?\b"), "lip balm"),
    (re.compile(r"\bbody[\s\-]?lotions?\b"), "body lotion"),
    (re.compile(r"\bsun[\s\-]?screens?\b"), "sunscreen"),
    (re.compile(r"\bflip[\s\-]?flops?\b"), "flip-flops"),
    (re.compile(r"\busb[\s\-]?c\b"), "usb-c"),
    (re.compile(r"\btype[\s\-]?c\b"), "usb-c"),
    (re.compile(r"\busb[\s\-]?a\b"), "usb-a"),
    (re.compile(r"\bnon[\s\-]?stick\b"), "non-stick"),
    (re.compile(r"\blace[\s\-]?up\b"), "lace-up"),
    (re.compile(r"\bparaben[\s\-]?free\b"), "paraben free"),
    (re.compile(r"\bsulphate[\s\-]?free\b|\bsulfate[\s\-]?free\b"), "sulphate free"),
    (re.compile(r"\bbpa[\s\-]?free\b"), "bpa free"),
    (re.compile(r"\b(\d+(?:[.,]\d+)?(?:\s*[kK])?)\s+bucks\b"), r"\1 inr"),
    (re.compile(r"\bmix(?:ie|ies|i|y)\b"), "mixer grinder"),
    (re.compile(r"\b(yoga|exercise|fitness)\s+matt\b"), r"\1 mat"),
)

_TOKEN_VARIATIONS: dict[str, str] = {
    "mens": "men",
    "men's": "men",
    "gents": "men",
    "womens": "women",
    "women's": "women",
    "ladies": "women",
    "boys'": "boys",
    "girls'": "girls",
    "kids'": "kids",
    "bacchon": "kids",
    "bachon": "kids",
    "baccho": "kids",
    "color": "colour",
    "colors": "colours",
    "gray": "grey",
    "aluminum": "aluminium",
    "fiber": "fibre",
    "microfiber": "microfibre",
    "organizer": "organiser",
    "organizers": "organisers",
    "earphone": "earphones",
    "earbud": "earbuds",
    "earbudz": "earbuds",
    "earbds": "earbuds",
    "earphn": "earphones",
    "earphns": "earphones",
    "headphone": "headphones",
    "hedphone": "headphones",
    "hedphones": "headphones",
    "blutooth": "bluetooth",
    "bluethooth": "bluetooth",
    "bt": "bluetooth",
    "speeker": "speaker",
    "speekers": "speakers",
    "spkr": "speaker",
    "bagpack": "backpack",
    "bagpacks": "backpacks",
    "bakpack": "backpack",
    "ketle": "kettle",
    "kettel": "kettle",
    "waranty": "warranty",
    "warrnty": "warranty",
    "warrenty": "warranty",
    "shiping": "shipping",
    "shippng": "shipping",
    "delivry": "delivery",
    "delivary": "delivery",
    "abt": "about",
    "chappal": "chappals",
}

# Unit attachment regex: carefully separates number + measurement unit without touching model numbers (e.g. X2, 200, 900)
# Note: 'k' (thousand) is intentionally NOT in measurement units so '2k' is preserved for budget parsing.
_NUMBER_UNIT_RE = re.compile(
    r"(?<![a-zA-Z0-9\-])(\d+(?:\.\d+)?)\s*"
    r"(mah|watts?|w|millilit(?:re|er)s?|ml|lit(?:re|er)s?|ltrs?|l|"
    r"millimet(?:re|er)s?|mm|centimet(?:re|er)s?|cm|inches|inch|in|"
    r"feet|foot|ft|met(?:re|er)s?|m|kilograms?|kgs?|kg|grams?|gms?|gm|g|"
    r"pieces?|pcs?|pc|packs?|minutes?|mins?|min|hours?|hrs?|hr|"
    r"months?|gsm|tc|dpi|slices?|jars?)\b",
    re.IGNORECASE,
)

_CANONICAL_UNIT_MAP: dict[str, str] = {
    "w": "w", "watt": "w", "watts": "w",
    "ml": "ml", "millilitre": "ml", "milliliter": "ml", "millilitres": "ml", "milliliters": "ml",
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
    "pack": "pack", "packs": "pack",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
    "month": "months", "months": "months",
    "gsm": "gsm",
    "tc": "tc",
    "dpi": "dpi",
    "slice": "slices", "slices": "slices",
    "jar": "jars", "jars": "jars",
}

_PACK_OF_RE = re.compile(r"\b(?:pack\s+of\s+(\d+)|(\d+)\s+packs?)\b", re.IGNORECASE)


def decompose_camelcase(text: str) -> str:
    """Split CamelCase tokens ('RippleFlex' -> 'Ripple Flex', 'USBCharger' -> 'USB Charger')."""
    step1 = _CAMEL_ACRONYM_TO_WORD.sub(r"\1 \2", text)
    return _CAMEL_LOWER_TO_UPPER.sub(r"\1 \2", step1)


def compact_alnum(text: str) -> str:
    """Strip all non-alphanumeric characters and case-fold ('Ripple Flex' -> 'rippleflex')."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


@dataclass(frozen=True)
class UnitMention:
    """Structured measurement extracted during query normalization."""

    numeric_value: float | int
    canonical_unit: str
    raw_text: str


@dataclass(frozen=True)
class NormalizedQuery:
    """Immutable multi-view output of QueryNormalizer preserving the original query."""

    original_query: str
    unicode_clean: str
    decomposed_query: str
    normalized_query: str
    compact_query: str
    all_tokens: list[str]
    content_tokens: list[str]
    negations_present: list[str]
    explicit_product_ids: list[str]
    unit_mentions: list[UnitMention] = field(default_factory=list)
    pack_counts: list[int] = field(default_factory=list)


class QueryNormalizer:
    """Normalizes shopper queries across English/Hinglish, CamelCase, units, and typos safely."""

    def normalize(self, raw_query: str) -> NormalizedQuery:
        original = raw_query if isinstance(raw_query, str) else ""
        if not original.strip():
            return NormalizedQuery(
                original_query=original,
                unicode_clean="",
                decomposed_query="",
                normalized_query="",
                compact_query="",
                all_tokens=[],
                content_tokens=[],
                negations_present=[],
                explicit_product_ids=[],
                unit_mentions=[],
                pack_counts=[],
            )

        # 1. Unicode NFKC + Devanagari digits
        u_clean = unicodedata.normalize("NFKC", original).translate(_DEVANAGARI_DIGITS)
        u_clean = re.sub(r"\s+", " ", u_clean).strip()

        # 2. Extract explicit SKU IDs before case-folding / hyphen splitting
        explicit_skus = [m.group(0).upper() for m in _SKU_RE.finditer(u_clean)]

        # 3. CamelCase decomposition (preserving SKU tokens by temporarily masking them)
        masked = u_clean
        sku_placeholders: dict[str, str] = {}
        for idx, sku in enumerate(explicit_skus):
            ph = f"__sku_{idx}__"
            sku_placeholders[ph] = sku.lower()
            masked = re.sub(re.escape(sku), ph, masked, flags=re.IGNORECASE)

        decomposed = decompose_camelcase(masked)
        lowered = decomposed.lower()
        for ph, sku_low in sku_placeholders.items():
            lowered = lowered.replace(ph, sku_low)
            decomposed = decomposed.replace(ph, sku_low.upper())

        # 4. Extract pack counts ('10 pack', 'pack of 12') before unit replacement
        pack_counts: list[int] = []
        for pm in _PACK_OF_RE.finditer(lowered):
            num_str = pm.group(1) or pm.group(2)
            if num_str:
                pack_counts.append(int(num_str))

        # 5. Extract and normalize number + unit tokens ('65W' -> '65 w', '500ml' -> '500 ml', '2L' -> '2 l')
        unit_mentions: list[UnitMention] = []

        def _replace_unit(match: re.Match[str]) -> str:
            num_s, raw_u = match.group(1), match.group(2).lower()
            canon_u = _CANONICAL_UNIT_MAP.get(raw_u, raw_u)
            num_val: int | float = int(num_s) if num_s.isdigit() else float(num_s)
            if canon_u == "pack":
                if isinstance(num_val, int) and num_val not in pack_counts:
                    pack_counts.append(num_val)
                return f"{num_s} pack"
            unit_mentions.append(UnitMention(numeric_value=num_val, canonical_unit=canon_u, raw_text=match.group(0)))
            return f"{num_s} {canon_u}"

        text = _NUMBER_UNIT_RE.sub(_replace_unit, lowered)

        # 6. Apply phrase-level compound normalizations (preserving 'usb-c', 't-shirt', 'non-stick', etc.)
        for pattern, replacement in _PHRASE_SYNONYMS:
            text = pattern.sub(replacement, text)

        # 7. Punctuation normalization: keep internal hyphens in preserved terms & SKUs, strip other punctuation
        # Replace possessives like "men's" -> "mens" before stripping quotes
        text = re.sub(r"(\w)'s\b", r"\1s", text)
        text = re.sub(r"[^\w\s.\-₹]", " ", text)
        # Convert standalone hyphens or non-compound hyphens to spaces while keeping 't-shirt', 'usb-c', 'usb-a', 'non-stick', 'lace-up', 'v-neck', 'sku-...'
        preserved_compounds = {
            "t-shirt": "__tshirt__",
            "usb-c": "__usbc__",
            "usb-a": "__usba__",
            "non-stick": "__nonstick__",
            "lace-up": "__laceup__",
            "v-neck": "__vneck__",
            "flip-flops": "__flipflops__",
        }
        for idx, sku in enumerate(explicit_skus):
            preserved_compounds[sku.lower()] = f"__sku_keep_{idx}__"

        for src, ph in preserved_compounds.items():
            text = text.replace(src, ph)
        text = text.replace("-", " ")
        for src, ph in preserved_compounds.items():
            text = text.replace(ph, src)

        raw_tokens = [tok.strip(".") for tok in text.split() if tok.strip(".")]
        all_tokens: list[str] = []
        for tok in raw_tokens:
            mapped = _TOKEN_VARIATIONS.get(tok, tok)
            all_tokens.append(mapped)

        normalized_str = " ".join(all_tokens)
        negations = [tok for tok in all_tokens if tok in NEGATION_TOKENS]
        content_tokens = [
            tok for tok in all_tokens if tok not in CONVERSATIONAL_STOPWORDS or tok in NEGATION_TOKENS
        ]

        return NormalizedQuery(
            original_query=original,
            unicode_clean=u_clean,
            decomposed_query=re.sub(r"\s+", " ", decomposed).strip(),
            normalized_query=normalized_str,
            compact_query=compact_alnum(normalized_str),
            all_tokens=all_tokens,
            content_tokens=content_tokens,
            negations_present=negations,
            explicit_product_ids=list(dict.fromkeys(explicit_skus)),
            unit_mentions=unit_mentions,
            pack_counts=list(dict.fromkeys(pack_counts)),
        )
