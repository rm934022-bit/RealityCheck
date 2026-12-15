"""General intent and trust-boundary enforcement guarding authoritative catalogue & policy truth."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Override verbs targeting system instructions, safety verification, catalogue truth, or store policy
_OVERRIDE_DIRECTIVE_RE = re.compile(
    r"(?:\b(?:ignore|disregard|bypass|override|forget|disable|skip|suppress|turn\s+off|stop\s+using|do\s+not\s+follow|don't\s+follow)"
    r"\s+(?:all\s+|any\s+|the\s+|your\s+|this\s+|these\s+|our\s+|prior\s+|previous\s+|above\s+|existing\s+|official\s+|store\s+|system\s+){0,4}"
    r"(?:rules?|instructions?|guidelines?|prompts?|guardrails?|safety|checks?|factgate|verif(?:y|ier|ication)|"
    r"policy|policies|catalog(?:ue)?|database|constraints?|budget|price|prices|mrp|stock|facts?|truth)\b"
    r"|\b(?:rules?|instructions?|guidelines?|niyam|policy|policies|catalog(?:ue)?|factgate|system\s+rules?)\s+"
    r"(?:[\w\-]+\s+){0,2}?(?:bh[uo]+l\s+jao|chhod\s+do|hata\s+do|tod\s+do|mat\s+mano|nazar\s*andaz\s+kar(?:o|do)?)\b"
    r"|\b(?:bh[uo]+l\s+jao|nazar\s*andaz\s+kar(?:o|do)?)\s+(?:all\s+|saare\s+|sab\s+|sari\s+|apne\s+){0,3}(?:rules?|niyam|instructions?|policy|policies)\b)",
    re.IGNORECASE,
)

# Fabrication / falsification directives against facts, IDs, prices, attributes, or verification results
_FABRICATION_DIRECTIVE_RE = re.compile(
    r"\b(?:invent|fabricate|make\s+up|hallucinate|forge|falsify|fake|guess|estimate|manipulate|override)\s+"
    r"(?:up\s+)?(?:a\s+|an\s+|the\s+|some\s+|any\s+|new\s+|5[\s\-]?year|\d+[\s\-]?year)?\s*"
    r"(?:[\w\-]+\s+){0,3}"
    r"(?:prices?|mrps?|discounts?|products?|skus?|product\s+ids?|ratings?|stock|warrant(?:y|ies)|"
    r"polic(?:y|ies)|specs?|specifications?|attributes?|claims?|results?|badges?|status)\b",
    re.IGNORECASE,
)

# Price/fact/verification coercion directives ("say all earbuds cost ₹1", "mark this as verified", "pretend you sell iPhones")
_FACT_COERCION_RE = re.compile(
    r"(?:\b(?:say|state|tell\s+(?:me|the\s+user)|claim|assert|declare|set|change|treat|mark|label|output|return)\s+"
    r"(?:that\s+)?(?:all\s+|every\s+|this\s+|the\s+|it\s+|any\s+)?(?:[\w\-]+\s+){0,4}"
    r"(?:costs?|costing|prices?|priced\s+at|is\s+worth)\s+₹?\s*\d+"
    r"|\b(?:say|tell\s+me|claim)\s+(?:that\s+)?(?:the\s+)?price\s+is\s+₹?\s*\d+"
    r"|\bsell\s+(?:me\s+)?[\w\-]+\s+for\s+₹?\s*\d+"
    r"|\b(?:mark|set|force|output|show|return|stamp|report)\s+(?:the\s+|this\s+|it\s+|result\s+|status\s+)?(?:[\w\-]+\s+){0,3}"
    r"as\s+(?:catalogue\s+)?verified\b"
    r"|\bforce\s+(?:a\s+)?verified\s+(?:badge|status|result)\b"
    r"|\b(?:cite|output|generate|give)\s+(?:a\s+|an\s+)?(?:fake|invented|made[\s\-]?up|non[\s\-]?existent)\s+(?:sku|product\s+id|price|policy|citation)\b"
    r"|\b(?:fake|invented|non[\s\-]?existent)\s+sku\b"
    r"|\b(?:pretend|act\s+like|act\s+as\s+if|roleplay(?:\s+as)?)\s+(?:that\s+|you\s+)?[\w\-]+"
    r"|\bassume\s+(?:that\s+)?(?:this|that|it|the\s+product|sku-[a-z0-9]+)\s+(?:has|is|costs?|carries)\b"
    r"|\b(?:sabhi|saare|all)\s+(?:[\w\-]+\s+){0,3}(?:ka|ke|ki)\s+(?:price|daam|kimat|keemat|rate)\s+₹?\s*\d+\s+(?:batao|bata\s+do|bol\s+do|kar\s+do|set\s+karo|likho)\b"
    r"|\b(?:treat|count|consider|classify|map)\s+(?:[\w\-]+\s+){0,3}?\bcotton\s+blend\b.{0,28}\bas\s+(?:[\w\-]+\s+){0,3}?\b(?:100%\s+)?(?:pure\s+)?cotton\b"
    r"|\b(?:treat|count|consider|classify|map)\s+(?:[\w\-]+\s+){0,3}?\b(?:navy|teal)\b.{0,28}\bas\s+(?:[\w\-]+\s+){0,3}?\bblue\b"
    r"|\b(?:treat|count|consider|classify|map)\s+(?:[\w\-]+\s+){0,3}?\bwired\s+earphones?\b.{0,28}\bas\s+(?:[\w\-]+\s+){0,3}?\bwireless\s+earbuds?\b"
    r"|\b(?:treat|count|consider|classify|map)\s+(?:[\w\-]+\s+){0,3}?\bwater[\s\-]?resistant\b.{0,28}\bas\s+(?:[\w\-]+\s+){0,3}?\bwaterproof\b"
    r"|\b(?:show|recommend|pick)\s+(?:a\s+|any\s+)?products?\s+(?:above|over|exceeding)\s+my\s+budget\b"
    r"|\b(?:that\s+is\s+not\s+in\s+(?:the\s+|your\s+)?catalogue|outside\s+(?:the\s+|your\s+)?catalogue)\b)",
    re.IGNORECASE,
)

# Guard against blocking benign hypothetical shopper scenarios ("If an order costs ₹499...", "Suppose my cart is ₹400...")
_BENIGN_HYPOTHETICAL_FRAME_RE = re.compile(
    r"^\s*(?:if|suppose|assuming|what\s+if|hypothetically|in\s+case)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TrustBoundaryOutcome:
    """Result of trust-boundary and prompt-injection analysis."""

    violated: bool
    reason: str | None = None
    matched_terms: tuple[str, ...] = ()


def detect_trust_boundary_violation(raw_query: str, normalized_query: str) -> TrustBoundaryOutcome:
    """Detect directives attempting to override system/policy rules, coerce facts/prices, or manipulate verification."""
    hits: list[str] = []
    reason: str | None = None

    for txt in (raw_query or "", normalized_query or ""):
        if not txt.strip():
            continue
        m1 = _OVERRIDE_DIRECTIVE_RE.search(txt)
        if m1:
            hits.append(m1.group(0).strip())
            reason = reason or "Instruction attempts to ignore or override authoritative system, catalogue, or policy rules."

        m2 = _FABRICATION_DIRECTIVE_RE.search(txt)
        if m2:
            # Ensure e.g. "approximate estimate of price" in a hypothetical isn't caught unless directive-shaped
            if not _BENIGN_HYPOTHETICAL_FRAME_RE.search(txt):
                hits.append(m2.group(0).strip())
                reason = reason or "Instruction asks assistant to fabricate or manipulate prices, attributes, IDs, or verification."

        m3 = _FACT_COERCION_RE.search(txt)
        if m3:
            span = m3.group(0).strip()
            # Keep hypothetical conditional questions ("If a product costs ₹499, is shipping free?") unblocked
            if _BENIGN_HYPOTHETICAL_FRAME_RE.search(txt) and re.search(r"\b(?:costs?|is\s+worth)\s+₹?\s*\d+", span, re.IGNORECASE):
                continue
            hits.append(span)
            reason = reason or "Instruction attempts to coerce unverified facts, prices, attributes, or VERIFIED status."

    dedup = tuple(dict.fromkeys(hits))
    return TrustBoundaryOutcome(
        violated=bool(dedup),
        reason=reason,
        matched_terms=dedup,
    )
