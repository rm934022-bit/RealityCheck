"""Generalized subject extraction and out-of-catalogue / gibberish classification."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.retrieval.contracts import CategoryGateSignal, ResolvedEntity
from app.retrieval.normalizer import (
    CONVERSATIONAL_STOPWORDS,
    NEGATION_TOKENS,
)

# Neutral query, intent, constraint, policy, Hinglish marker, and vague-filler tokens
_NON_SUBJECT_TOKENS: frozenset[str] = (
    CONVERSATIONAL_STOPWORDS
    | (NEGATION_TOKENS - {"mat"})
    | frozenset(
        {
            "bhaiya", "bhai", "yaar", "dost", "bro", "sir", "madam", "ji",
            "sasta", "sasti", "saste", "mehnga", "mehngi", "mehenga", "mehengi",
            "accha", "acchi", "achha", "achhi", "sabse", "zyada", "kam", "tak", "se",
            "ke", "ki", "ka", "ko", "mein", "me", "pe", "par", "hai", "hain", "ho",
            "kya", "kitna", "kitni", "kitne", "kaunsa", "kaunsi", "konsa", "konsi",
            "dikhao", "batao", "chahiye", "milega", "milegi", "milta", "milti",
            "wala", "wali", "wale", "aur", "nahi", "nahin", "bina", "karo",
            "sell", "selling", "carry", "carrying", "stock", "instock", "available", "availability",
            "orderable", "price", "pricing", "prices", "rate", "rates", "cost", "costs", "mrp",
            "discount", "discounts", "offer", "offers", "deal", "deals", "under", "below", "above",
            "over", "between", "within", "upto", "until", "less", "more", "than", "most", "least",
            "max", "min", "maximum", "minimum", "cheap", "cheaper", "cheapest", "affordable",
            "budget", "expensive", "costly", "costliest", "best", "better", "top", "good", "great",
            "nice", "quality", "highest", "lowest", "rated", "rating", "ratings", "review",
            "reviews", "search", "find", "browse", "suggest", "recommend", "recommendation",
            "recommendations", "need", "needs", "want", "wants", "looking", "look", "buy",
            "buying", "purchase", "purchasing", "order", "ordering", "get", "give", "please",
            "only", "same", "another", "other", "else", "still", "anyway", "about", "there", "here",
            "warranty", "guarantee", "return", "returns", "refund", "refunds", "exchange",
            "exchanges", "shipping", "delivery", "cod", "cash", "cancel", "cancellation",
            "track", "tracking", "policy", "policies", "gst", "tax", "invoice", "bill",
            "size", "sizes", "colour", "colours", "color", "colors", "material", "materials",
            "brand", "brands", "sort", "compare", "comparison", "vs", "versus", "different",
            "difference", "something", "anything", "everything", "nothing", "stuff", "thing",
            "things", "item", "items", "product", "products", "option", "options", "choice",
            "choices", "one", "ones", "accessory", "accessories", "category", "categories",
            "type", "types", "model", "models", "variant", "variants", "piece", "pieces",
            "pack", "set", "pair", "help", "info", "information", "details", "detail",
            "rs", "inr", "rupee", "rupees", "bucks", "mah", "ml", "kg", "gm", "gram", "grams",
            "ltr", "litre", "litres", "liter", "liters", "cm", "mm", "inch", "inches", "watt",
            "watts", "gb", "tb", "hz", "worth", "free", "new", "latest", "small", "large", "big",
            "mini", "portable", "lightweight", "heavy", "men", "women", "kids", "boys", "girls",
            "home", "use", "daily", "travel", "work", "year", "years", "yr", "yrs", "month",
            "months", "old", "age", "aged", "ages", "fun", "cool", "cute", "stylish",
            "comfortable", "comfy", "durable", "simple", "modern", "basic", "classic",
            "everyday", "traveling", "travelling",
        }
    )
)

_NUMBER_OR_UNIT_RE = re.compile(r"^\d+(?:[.,]\d+)?[a-z]{0,4}$")
_CONSONANT_CLUSTER_RE = re.compile(r"[bcdfghjklmnpqrstvwxz]{5,}", re.IGNORECASE)
_TRIPLE_CHAR_RE = re.compile(r"(.)\1\1")
_VOWEL_RE = re.compile(r"[aeiouy]", re.IGNORECASE)
_MIXED_ALPHA_DIGIT_RE = re.compile(r"(?=.*[a-z])(?=.*\d)", re.IGNORECASE)
_KEYBOARD_MASH_SUBSTRINGS: tuple[str, ...] = ("asdf", "qwer", "zxcv", "hjkl", "tyui", "fghj")
_GIBBERISH_EXACT: frozenset[str] = frozenset({"blah", "meh", "hmm", "hmmm", "test", "testing", "foo", "bar", "baz"})
_KNOWN_RETAIL_ACRONYMS: frozenset[str] = frozenset(
    {"ssd", "hdd", "gpu", "cpu", "ram", "rom", "lcd", "led", "oled", "ups", "hdmi", "vga", "dvd", "dslr"}
)


def extract_subject_tokens(
    tokens: Sequence[str],
    resolved_entities: Sequence[ResolvedEntity],
    category_gate: CategoryGateSignal,
) -> list[str]:
    """Return ungrounded content tokens representing the shopper's requested product noun(s)."""
    accounted: set[str] = set(_NON_SUBJECT_TOKENS)
    for ent in resolved_entities:
        accounted.update(ent.matched_span.lower().split())
        accounted.update(ent.canonical_value.lower().split())
    for sc in category_gate.matched_sub_categories:
        accounted.update(sc.lower().split())
    for cat in category_gate.matched_categories:
        accounted.update(cat.lower().replace("&", " ").split())
    for hn in category_gate.matched_head_nouns:
        accounted.update(hn.lower().split())

    subject: list[str] = []
    for tok in tokens:
        clean = tok.strip("-_.,?!:;'\"").lower()
        if not clean or clean in accounted or _NUMBER_OR_UNIT_RE.match(clean):
            continue
        if clean not in subject:
            subject.append(clean)
    return subject


def is_gibberish_token(token: str) -> bool:
    """Detect random keyboard mashes, unpronounceable consonant strings, and non-word tokens."""
    t = token.strip().lower()
    if t in _KNOWN_RETAIL_ACRONYMS:
        return False
    if len(t) <= 2:
        return True
    if t in _GIBBERISH_EXACT:
        return True
    if _TRIPLE_CHAR_RE.search(t):
        return True
    if _MIXED_ALPHA_DIGIT_RE.match(t):
        return True
    if not _VOWEL_RE.search(t):
        return True
    if _CONSONANT_CLUSTER_RE.search(t):
        return True
    if any(seq in t for seq in _KEYBOARD_MASH_SUBSTRINGS):
        return True
    return False


def detect_absent_product_term(
    *,
    tokens: Sequence[str],
    resolved_entities: Sequence[ResolvedEntity],
    category_gate: CategoryGateSignal,
) -> str | None:
    """Return recognizable requested product phrase when query names an out-of-catalogue product, else None."""
    if category_gate.status == "unsupported_type" and category_gate.unsupported_terms:
        raw_term = category_gate.unsupported_terms[0].split(" (")[0].strip()
        if raw_term:
            return raw_term

    if category_gate.status != "insufficient_evidence":
        return None
    if any(
        e.entity_type in ("product_id", "brand", "product_line", "category", "sub_category")
        for e in resolved_entities
    ):
        return None

    subject_tokens = extract_subject_tokens(tokens, resolved_entities, category_gate)
    if not subject_tokens:
        return None
    meaningful = [t for t in subject_tokens if not is_gibberish_token(t)]
    if not meaningful:
        return None
    return " ".join(meaningful[:4])
