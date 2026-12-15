"""Generalizable English, Romanized Hinglish, and Devanagari Hindi expression lexicon."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Common Devanagari shopping phrases normalized safely into Romanized equivalents before pattern matching
DEVANAGARI_PHRASE_MAP: tuple[tuple[str, str], ...] = (
    ("कितने का", "kitne ka"),
    ("कितने की", "kitne ki"),
    ("कितने के", "kitne ke"),
    ("क्या कीमत", "kya price"),
    ("कीमत", "price"),
    ("दाम", "daam"),
    ("सबसे सस्ता", "sabse sasta"),
    ("सबसे सस्ती", "sabse sasti"),
    ("सबसे महंगा", "sabse mehenga"),
    ("सबसे महंगी", "sabse mehengi"),
    ("सबसे बड़ा", "sabse bada"),
    ("सबसे छोटा", "sabse chota"),
    ("स्टॉक में", "stock me"),
    ("उपलब्ध", "available"),
    ("दिखाओ", "dikhao"),
    ("बताओ", "batao"),
    ("चाहिए", "chahiye"),
    ("वारंटी", "warranty"),
    ("वापसी", "return"),
    ("रिफंड", "refund"),
    ("कैंसल", "cancel"),
    ("डिलीवरी", "delivery"),
    ("नहीं", "nahi"),
    ("बिना", "bina"),
    ("सिर्फ", "sirf"),
    ("के अंदर", "ke andar"),
    ("से कम", "se kam"),
    ("से ज्यादा", "se zyada"),
    ("से ज़्यादा", "se zyada"),
    ("तक", "tak"),
    ("या", "ya"),
    ("और", "aur"),
    ("हैं", "hain"),
    ("है", "hai"),
    ("कौनसा", "kaunsa"),
    ("कौनसी", "kaunsi"),
    ("फर्क", "farak"),
)

# Conversational Hinglish vocabulary markers used for deterministic language / code-mix detection
HINGLISH_LEXICAL_MARKERS: frozenset[str] = frozenset(
    {
        "kitne", "kitna", "kitni", "kaunsa", "kaunsi", "konsa", "konsi", "kya", "kaise", "kab",
        "kaha", "kahan", "kyun", "hai", "hain", "ho", "hoga", "hogi", "tha", "wali", "wala",
        "wale", "chahiye", "dikhao", "dikha", "dikhana", "batao", "bata", "milega", "milegi",
        "milta", "milti", "milte", "andar", "upar", "zyada", "jyada", "kam", "tak", "sasta",
        "sasti", "saste", "mehenga", "mehnga", "mehengi", "sabse", "nahi", "nahin", "bina",
        "sirf", "keval", "farak", "antar", "daam", "kimat", "keemat", "kharab", "tuta", "khol",
        "wapas", "paisa", "alag", "lagega", "karu", "kare", "sakte", "sakti", "iska", "uska",
        "iske", "uske", "inme", "isme", "dono", "wahi", "wohi", "pehle", "baad", "badha",
        "ghata", "moti", "mota", "bhari", "bhaari", "halka", "bada", "chota", "lamba", "paani",
        "pani", "ghar", "dho", "dhona", "bacchon", "bachon", "payal", "chappal", "pankha",
        "dabba", "chadar", "rupaye", "rupaiye", "ya", "aur",
    }
)

# Conversational abbreviations & informal spellings (applied as word-level expansions)
CONVERSATIONAL_ABBREVIATIONS: dict[str, str] = {
    "pls": "please",
    "plz": "please",
    "wht": "what",
    "hw": "how",
    "avl": "available",
    "avail": "available",
    "stk": "stock",
    "warr": "warranty",
    "ret": "return",
    "del": "delivery",
    "cod": "cod",
    "bt": "bluetooth",
    "anc": "noise cancellation",
    "qty": "quantity",
    "specs": "specifications",
    "diff": "difference",
    "vs": "vs",
    "b/w": "between",
    "btw": "between",
    "max": "maximum",
    "min": "minimum",
    "approx": "approximately",
    "orgs": "organisers",
    "temp": "temperature",
}


@dataclass(frozen=True)
class ExpressionPatternGroup:
    """Compiled bilingual regex group representing a reusable semantic cue."""

    name: str
    description: str
    patterns: tuple[re.Pattern[str], ...]

    def matches(self, text: str) -> list[str]:
        hits: list[str] = []
        for rx in self.patterns:
            for m in rx.finditer(text):
                span = m.group(0).strip()
                if span and span not in hits:
                    hits.append(span)
        return hits

    def has_match(self, text: str) -> bool:
        return any(rx.search(text) for rx in self.patterns)


def _c(*regexes: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(r, re.IGNORECASE) for r in regexes)


EXPRESSION_GROUPS: dict[str, ExpressionPatternGroup] = {
    "price_inquiry": ExpressionPatternGroup(
        name="price_inquiry",
        description="Requests selling price (price_inr)",
        patterns=_c(
            r"\b(?:kitne\s+k[aei]|kitna\s+price|kya\s+price|kya\s+rate|kya\s+daam|daam\s+kya|keemat|kimat)\b",
            r"\b(?:how\s+much(?!\s+(?:discount|off|warranty|weight|capacity|power|wattage|time|days))|what\s+is\s+the\s+(?:price|cost|rate)|price\s+of|cost\s+of|selling\s+price)\b",
            r"\b(?:price|rate|cost|daam|kimat|keemat)\s*\??$",
            r"\b(?:price|rate|daam)\s+(?:kya|batao|bata|tell)\b",
        ),
    ),
    "mrp_inquiry": ExpressionPatternGroup(
        name="mrp_inquiry",
        description="Requests Maximum Retail Price (mrp_inr)",
        patterns=_c(
            r"\b(?:mrp|maximum\s+retail\s+price|original\s+price|printed\s+price|list\s+price|asli\s+daam)\b",
        ),
    ),
    "discount_inquiry": ExpressionPatternGroup(
        name="discount_inquiry",
        description="Requests discount amount or percentage (discount_inr)",
        patterns=_c(
            r"\b(?:kitna\s+discount|kya\s+discount|discount\s+kitna|kitni\s+chhoot|kitna\s+off|how\s+much\s+(?:discount|off))\b",
            r"(?<!highest\s)(?<!biggest\s)(?<!zyada\s)\bdiscount\b(?!\s+(?:items?|codes?|vouchers?|coupons?))",
        ),
    ),
    "stock_fact_inquiry": ExpressionPatternGroup(
        name="stock_fact_inquiry",
        description="Factual stock check on a product (does NOT exclude out_of_stock products)",
        patterns=_c(
            r"\b(?:stock\s+m(?:e|ein)\s+hai|in\s+stock\s*\?|is\s+[\w\s\-'’]+\s+(?:in\s+stock|available)|check\s+(?:if\s+)?[\w\s\-'’]+\s+(?:is\s+)?(?:in\s+stock|available)|available\s+hai(?:\s+kya)?)\b",
            r"\b(?:check\s+stock|stock\s+status|availability\s+of|out\s+of\s+stock\s+hai|can\s+(?:i|we)\s+(?:order|buy|purchase)|orderable|stock\s*\??$)\b",
            r"(?:stock|available|\bSKU-[A-Z0-9]{4,}\b).*?\bmilega\s+kya\b",
        ),
    ),
    "mandatory_availability_filter": ExpressionPatternGroup(
        name="mandatory_availability_filter",
        description="Selection filter requiring orderable products (in_stock or low_stock)",
        patterns=_c(
            r"\b(?:jo\s+stock\s+m(?:e|ein)\s+ho|stock\s+m(?:e|ein)\s+(?:wale|wali|wala)|sirf\s+in\s+stock|only\s+in\s+stock)\b",
            r"\b(?:in[\s\-]stock\s+(?:only|ones|options|products|items|bedsheets?|shoes?|kurtas?|kurtis?|mats?))\b",
            r"^(?!.*\?)(?!.*\bSKU-[A-Z0-9]+\b).*\bonly\b.*\bin[\s\-]stock\b",
            r"\b(?:currently\s+available|available\s+(?:ones|options|products|items)\s*(?:only)?|ready\s+to\s+order)\b",
            r"\b(?:show|find|list|get)\s+(?:only\s+)?in[\s\-]stock\b",
        ),
    ),
    "browse_or_search": ExpressionPatternGroup(
        name="browse_or_search",
        description="Browse / list / search multiple matching options",
        patterns=_c(
            r"^\s*(?:show|list|find|display)\b",
            r"\b(?:dikhao|dikha\s+do|dikhana|show\s+me|show\s+all|list\s+all|find\s+me|options\s+for|some\s+options)\b",
            r"\b(?:chahiye|need\s+(?:a|an|some|something)|looking\s+for|want\s+to\s+buy|search\s+for|got\s+any|do\s+you\s+(?:have|sell|carry))\b",
            r"(?<!stock\s)\b(?:milega|milegi|milte)\s+kya\b",
        ),
    ),
    "recommendation_cue": ExpressionPatternGroup(
        name="recommendation_cue",
        description="Requests suggestions or recommendations",
        patterns=_c(
            r"\b(?:recommend|suggest|suggestion|best\s+option\s+for|good\s+for|kauns[ai]\s+(?:lena\s+chahiye|behtar|bhetar)|suggest\s+karo)\b",
        ),
    ),
    "mandatory_marker": ExpressionPatternGroup(
        name="mandatory_marker",
        description="Explicit hard-requirement intensifiers",
        patterns=_c(
            r"\b(?:only|strictly|must\s+be|must\s+have|sirf|keval|pakka|zaroor)\b",
        ),
    ),
    "soft_preference_marker": ExpressionPatternGroup(
        name="soft_preference_marker",
        description="Soft preference or subjective quality cues",
        patterns=_c(
            r"\b(?:prefer|preferably|ideally|if\s+possible|nice\s+to\s+have|ho\s+sake\s+toh|pasand)\b",
            r"\b(?:comfortable|stylish|trendy|premium\s+feel|aesthetic|durable|classy|cute|smart\s+looking)\b",
        ),
    ),
    "comparison_cue": ExpressionPatternGroup(
        name="comparison_cue",
        description="Explicit comparison between two or more products/variants",
        patterns=_c(
            r"\b(?:compare|comparison|versus|vs\.?|difference\s+between|diff\s+between|farak\s+kya|kya\s+farak|antar\s+kya)\b",
            r"\b(?:which\s+(?:one\s+)?is\s+(?:cheaper|costlier|more\s+expensive|better|lighter|heavier|bigger|smaller|higher\s+rated))\b",
            r"\b(?:which\s+(?:one\s+)?should\s+i\s+(?:buy|choose|pick|get|go\s+with))\b",
            r"\b(?:which\s+(?:[\w\-]+\s+){0,3}(?:weighs?\s+(?:less|more)|costs?\s+(?:less|more)|is\s+(?:cheaper|lighter|heavier|better)))\b",
            r"\b(?:which\s+(?:one\s+)?has\s+(?:more|less|longer|shorter|higher|lower|bigger|smaller|better))\b",
            r"\b(?:kauns[ai]\s+(?:sasta|mehenga|mehnga|better|behtar|bhetar|accha|acha|bada|chota|halka|bhari|bhaari))\b",
            r"\b(?:in\s+dono\s+m(?:e|ein)|between\s+the\s+two)\b",
        ),
    ),
    "superlative_cue": ExpressionPatternGroup(
        name="superlative_cue",
        description="Superlative ranking across an eligible product pool",
        patterns=_c(
            r"\b(?:cheapest|lowest\s+price|least\s+expensive|most\s+affordable|sabse\s+sast[aei]|sabse\s+kam\s+(?:price|daam))\b",
            r"\b(?:sast[aei]\s+wal[aei]\s+(?:dikhao|chahiye)|(?:dikhao|show|find)\s+[\w\s\-]*\bsast[aei]\s+wal[aei])\b",
            r"(?<!not\s)\b(?:cheap|affordable|budget[\s\-]?friendly|inexpensive|economical)\b(?!\s+quality)",
            r"\b(?:most\s+expensive|costliest|highest\s+price|sabse\s+meh(?:e)?ng[aei]|sabse\s+zyada\s+(?:price|daam))\b",
            r"\b(?:highest\s+rated|top\s+rated|best\s+rated|sabse\s+acch[ai]\s+rating)\b",
            r"\b(?:highest\s+discount|biggest\s+discount|maximum\s+discount|sabse\s+zyada\s+discount)\b",
            r"\b(?:largest|biggest|highest\s+capacity|maximum\s+capacity|sabse\s+bad[aei]|sabse\s+zyada\s+capacity)\b",
            r"\b(?:smallest|lowest\s+weight|lightest|heaviest|thickest|thinnest|sabse\s+chot[aei]|sabse\s+halk[aei]|sabse\s+bha?ari|sabse\s+mot[aei])\b",
        ),
    ),
    "negation_or_exclusion": ExpressionPatternGroup(
        name="negation_or_exclusion",
        description="Negated attribute/value/entity exclusions",
        patterns=_c(
            r"\b(?:not|no|without|except|excluding|other\s+than|apart\s+from)\b",
            r"\b(?:nahi|nahin|mat\s+dikhana|mat\s+dikhao|bina|chhod\s+ke|alawa)\b",
        ),
    ),
    "context_anaphora": ExpressionPatternGroup(
        name="context_anaphora",
        description="Pronouns and relative expressions referencing earlier conversation turns",
        patterns=_c(
            r"\b(?:this\s+one|that\s+one|these\s+two|both\s+of\s+them|the\s+first\s+one|the\s+second\s+one|the\s+third\s+one)\b",
            r"\b(?:the\s+cheaper\s+one|the\s+costlier\s+one|same\s+brand|same\s+model|same\s+colour)\b",
            r"\b(?:aur\s+sast[aei]|thoda\s+sast[aei]|budget\s+badha|budget\s+increase|iska|uska|iske|uske|inme|isme|dono|wahi|wohi)\b",
            r"\b(?:its\s+(?:price|mrp|discount|warranty|material|colour|color|size|sizes|stock|weight|capacity|rating|wattage|power))\b",
            r"\b(?:does\s+this|is\s+that\s+(?:speaker|earbuds?|earphones?|bottle|bag|backpack|shirt|t\-shirt|kurta|shoes?|sneakers?|kettle|trimmer|charger|product|item))\b",
            r"\b(?:(?:buy|purchase|order|return|exchange|cancel)\s+(?:this|that|it)|(?:this|that)\s+right\s+now)\b",
            r"\b(?:only\s+\w+\s+now|instead\s+of|ab\s+sirf)\b",
        ),
    ),
}


def transliterate_devanagari_phrases(text: str) -> tuple[str, list[str]]:
    """Map common Devanagari Hindi retail expressions to Romanized Hinglish while tracking matched phrases."""
    matched: list[str] = []
    out = text
    for dev_phrase, roman_phrase in DEVANAGARI_PHRASE_MAP:
        if dev_phrase in out:
            matched.append(dev_phrase)
            out = out.replace(dev_phrase, f" {roman_phrase} ")
    return out, matched


def total_bilingual_pattern_count() -> int:
    return (
        sum(len(g.patterns) for g in EXPRESSION_GROUPS.values())
        + len(DEVANAGARI_PHRASE_MAP)
        + len(CONVERSATIONAL_ABBREVIATIONS)
    )
