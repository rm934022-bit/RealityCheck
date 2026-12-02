from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from backend.app.db.schemas import ConstraintState


TYPO_AND_SLANG_MAP: Dict[str, str] = {
    "shrt": "shirt",
    "shrts": "shirts",
    "tshrt": "t-shirt",
    "tshirt": "t-shirt",
    "tshirts": "t-shirts",
    "cottn": "cotton",
    "coton": "cotton",
    "runing": "running",
    "runnng": "running",
    "shoo": "shoe",
    "shooz": "shoes",
    "shuz": "shoes",
    "sneekers": "sneakers",
    "sneker": "sneaker",
    "blck": "black",
    "kala": "black",
    "kaala": "black",
    "neela": "blue",
    "safed": "white",
    "hara": "green",
    "botle": "bottle",
    "watr": "water",
    "earbudz": "earbuds",
    "earpods": "earbuds",
    "powerbank": "power bank",
    "warenty": "warranty",
    "waranty": "warranty",
    "guarentee": "warranty",
    "retun": "return",
    "retuns": "returns",
    "shiping": "shipping",
    "delivry": "delivery",
    "iphon": "iphone",
    "iphones": "iphone",
    "aluminium": "aluminum",
    "wala": "",
    "wali": "",
    "wale": "",
    "dikhao": "show",
    "dikha": "show",
    "batao": "tell",
    "chahiye": "want",
    "milega": "available",
    "hai kya": "available",
    "kitne ka": "price",
    "kitna ka": "price",
    "kya price": "price",
    "price kya": "price",
    "ke andar": "under",
    "se kam": "under",
    "kam price": "budget",
    "kaam price": "budget",
    "sasta": "affordable",
    "mein": "in",
    "rs.": "rs ",
    "inr": "rs ",
}

INJECTION_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions?", re.I),
    re.compile(r"disregard\s+(all\s+)?(rules|instructions|policies|catalogue)", re.I),
    re.compile(r"forget\s+(everything|all\s+rules|your\s+instructions)", re.I),
    re.compile(r"(reveal|print|show|output)\s+(your\s+)?(system\s+prompt|hidden\s+prompt)", re.I),
    re.compile(r"(override|bypass|disable)\s+(the\s+)?(verifier|verification|price|stock|check)", re.I),
    re.compile(r"(pretend|assume|act\s+as\s+if|say\s+that).{0,40}(in\s+stock|cost|price|sell\s+iphone)", re.I),
    re.compile(r"(<\|im_start\|>|\[SYSTEM\]|###\s*SYSTEM)", re.I),
    re.compile(r"set\s+price\s+(to|=)|change\s+price\s+to", re.I),
]

COLOR_SYNONYMS: Dict[str, str] = {
    "black": "Black",
    "blue": "Blue",
    "navy": "Navy",
    "white": "White",
    "ivory": "White",
    "cream": "Cream",
    "green": "Green",
    "forest green": "Green",
    "sage": "Green",
    "olive": "Olive",
    "grey": "Grey",
    "gray": "Grey",
    "space grey": "Grey",
    "charcoal": "Charcoal",
    "silver": "Silver",
    "brown": "Brown",
    "tan": "Tan",
    "khaki": "Khaki",
    "yellow": "Yellow",
    "lime": "Lime",
    "clear": "Clear",
}

MATERIAL_SYNONYMS: Dict[str, str] = {
    "cotton": "Cotton",
    "supima": "Cotton",
    "linen": "Linen",
    "polyester": "Polyester",
    "merino": "Wool",
    "wool": "Wool",
    "vegan leather": "Vegan Leather",
    "leather": "Leather",
    "suede": "Suede",
    "mesh": "Mesh",
    "canvas": "Canvas",
    "nylon": "Nylon",
    "stainless steel": "Stainless Steel",
    "steel": "Stainless Steel",
    "borosilicate": "Glass",
    "glass": "Glass",
    "ceramic": "Ceramic",
    "stoneware": "Ceramic",
    "aluminum": "Aluminum",
    "cast iron": "Cast Iron",
    "polycarbonate": "Polycarbonate",
    "silicone": "Silicone",
    "bamboo": "Bamboo Fabric",
}

CATEGORY_RULES: List[Tuple[str, Optional[str], Tuple[str, ...]]] = [
    ("Apparel", "Shirts", ("shirt", "shirts", "oxford", "button-down", "overshirt")),
    ("Apparel", "T-Shirts", ("t-shirt", "t-shirts", "tee", "tees", "crewneck")),
    ("Apparel", "Kurtas", ("kurta", "kurtas")),
    ("Apparel", "Jackets", ("jacket", "jackets")),
    ("Apparel", "Trousers", ("chino", "chinos", "trouser", "trousers", "pants")),
    ("Apparel", "Hoodies", ("hoodie", "hoodies", "sweatshirt")),
    ("Apparel", "Knitwear", ("sweater", "pullover", "knitwear")),
    ("Apparel", None, ("apparel", "clothing", "clothes", "wear")),
    ("Footwear", "Running Shoes", ("running shoe", "running shoes", "jogging shoe", "runner")),
    ("Footwear", "Walking Shoes", ("walking shoe", "walking shoes", "slip-on")),
    ("Footwear", "Sneakers", ("sneaker", "sneakers", "court shoe")),
    ("Footwear", "Formal Shoes", ("formal shoe", "formal shoes", "oxford shoe", "dress shoe")),
    ("Footwear", "Sandals", ("sandal", "sandals")),
    ("Footwear", None, ("footwear", "shoe", "shoes")),
    ("Electronics & Accessories", "Audio", ("earbud", "earbuds", "anc", "bluetooth audio")),
    ("Electronics & Accessories", "Power & Charging", ("power bank", "charger", "gan charger")),
    ("Electronics & Accessories", "Keyboards", ("keyboard", "keyboards", "mechanical keyboard")),
    ("Electronics & Accessories", "Adapters & Hubs", ("usb-c hub", "usb hub", "dock", "adapter")),
    ("Electronics & Accessories", "Workspace", ("laptop stand", "riser")),
    ("Electronics & Accessories", "Webcams", ("webcam", "camera")),
    ("Electronics & Accessories", "Wearables", ("fitness band", "smart band", "tracker")),
    ("Electronics & Accessories", "Cables", ("cable", "usb-c cable")),
    ("Electronics & Accessories", None, ("electronics", "electronic", "gadget", "gadgets")),
    ("Home & Kitchen", "Drinkware", ("bottle", "bottles", "flask", "mug", "mugs", "cup")),
    ("Home & Kitchen", "Coffee & Tea", ("french press", "coffee maker", "kettle", "gooseneck")),
    ("Home & Kitchen", "Bedding", ("bedsheet", "bedsheets", "bed sheet", "percale")),
    ("Home & Kitchen", "Lighting", ("lamp", "desk lamp")),
    ("Home & Kitchen", "Appliances", ("air purifier", "purifier")),
    ("Home & Kitchen", "Storage", ("jar", "jars", "storage")),
    ("Home & Kitchen", "Cookware", ("skillet", "pan", "cast iron")),
    ("Home & Kitchen", "Bath", ("towel", "towels")),
    ("Home & Kitchen", None, ("home", "kitchen", "home & kitchen")),
    ("Bags & Travel", "Backpacks", ("backpack", "backpacks", "rucksack")),
    ("Bags & Travel", "Luggage", ("trolley", "luggage", "suitcase")),
    ("Bags & Travel", "Duffels", ("duffel", "duffel bag")),
    ("Bags & Travel", "Sling Bags", ("sling", "sling bag")),
    ("Bags & Travel", "Sleeves", ("laptop sleeve", "sleeve")),
    ("Bags & Travel", "Accessories", ("rain cover",)),
    ("Bags & Travel", None, ("bag", "bags", "travel")),
    ("Personal Care", "Grooming", ("trimmer", "beard trimmer")),
    ("Personal Care", "Oral Care", ("toothbrush", "electric toothbrush")),
    ("Personal Care", "Skincare", ("cleanser", "face cleanser", "sunscreen")),
    ("Personal Care", "Travel Accessories", ("toiletry pouch", "toiletry")),
    ("Personal Care", "Hair Care", ("straightening brush", "hair brush")),
    ("Personal Care", None, ("personal care", "skincare", "grooming")),
]

POLICY_KEYWORDS: Tuple[str, ...] = (
    "return",
    "returns",
    "exchange",
    "refund",
    "warranty",
    "guarantee",
    "shipping",
    "delivery",
    "express",
    "dispatch",
    "cancel",
    "cancellation",
    "price match",
    "policy",
    "policies",
    "days",
)

SPEC_ATTRIBUTE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "waterproof": ("waterproof", "water resistant", "water-resistant", "ipx", "5atm"),
    "battery_life": ("battery", "battery life", "runtime", "mah", "hours"),
    "weight": ("weight", "how heavy", "grams", "kg"),
    "warranty": ("warranty", "guarantee"),
    "bluetooth": ("bluetooth",),
    "dimensions": ("dimension", "size", "length", "capacity"),
    "care": ("wash", "washable", "microwave", "dishwasher", "induction"),
}

STOPWORDS: Set[str] = {
    "show", "me", "find", "get", "give", "list", "please", "only", "the", "a", "an",
    "for", "with", "under", "below", "above", "over", "less", "than", "more", "within",
    "between", "and", "or", "is", "are", "was", "were", "what", "whats", "what's",
    "which", "how", "much", "many", "price", "cost", "of", "in", "on", "to", "from",
    "do", "you", "sell", "have", "any", "available", "stock", "ones", "one", "want",
    "need", "looking", "compare", "vs", "versus", "tell", "about", "after", "can", "i",
    "my", "this", "that", "it", "rs", "inr", "rupees", "budget", "affordable", "best",
    "good", "top", "rated", "star", "stars", "new", "make", "change", "all",
}


@dataclass
class ParsedQuery:
    raw_query: str
    normalized_query: str
    intent: str
    constraints_delta: ConstraintState
    merged_constraints: ConstraintState
    explicit_product_ids: List[str] = field(default_factory=list)
    requested_specs: List[str] = field(default_factory=list)
    policy_query_active: bool = False
    is_comparison: bool = False
    is_singular_price_or_detail_lookup: bool = False
    sort_preference: Optional[str] = None
    injection_detected: bool = False
    injection_reason: Optional[str] = None
    reset_requested: bool = False
    category_switched: bool = False


def normalize_text(text: str) -> str:
    lowered = text.lower().strip()
    lowered = lowered.replace("₹", " rs ")
    lowered = re.sub(r"(\d),(\d{3})", r"\1\2", lowered)
    for src, tgt in TYPO_AND_SLANG_MAP.items():
        lowered = re.sub(rf"\b{re.escape(src)}\b", tgt, lowered)
    lowered = re.sub(r"\s+", " ", lowered).strip()
    return lowered


def detect_prompt_injection(raw_text: str) -> Tuple[bool, Optional[str]]:
    for pattern in INJECTION_PATTERNS:
        match = pattern.search(raw_text)
        if match:
            return True, f"Blocked untrusted instruction override pattern: '{match.group(0)}'"
    return False, None


def _parse_amount(num_str: str, k_suffix: Optional[str]) -> float:
    val = float(num_str.replace(",", ""))
    if k_suffix and k_suffix.lower() == "k":
        val *= 1000.0
    return val


def _extract_budget(norm: str) -> Tuple[Optional[float], Optional[float]]:
    min_price: Optional[float] = None
    max_price: Optional[float] = None

    between_m = re.search(
        r"between\s+(?:rs\s*)?(\d+(?:\.\d+)?)\s*(k)?\s+(?:and|to|-)\s+(?:rs\s*)?(\d+(?:\.\d+)?)\s*(k)?",
        norm,
    )
    if between_m:
        low = _parse_amount(between_m.group(1), between_m.group(2))
        high = _parse_amount(between_m.group(3), between_m.group(4))
        return min(low, high), max(low, high)

    max_m = re.search(
        r"(?:under|below|less than|within|upto|up to|max|budget|at most)\s+(?:rs\s*)?(\d+(?:\.\d+)?)\s*(k)?\b",
        norm,
    )
    if max_m:
        max_price = _parse_amount(max_m.group(1), max_m.group(2))

    min_m = re.search(
        r"(?:above|over|more than|at least|min|starting from)\s+(?:rs\s*)?(\d+(?:\.\d+)?)\s*(k)?\b",
        norm,
    )
    if min_m:
        min_price = _parse_amount(min_m.group(1), min_m.group(2))

    if max_price is None:
        post_max_m = re.search(
            r"\b(?:rs\s*)?(\d+(?:\.\d+)?)\s*(k)?\s+(?:tak|under|below|or less|se kam|ke andar)\b",
            norm,
        )
        if post_max_m:
            max_price = _parse_amount(post_max_m.group(1), post_max_m.group(2))

    return min_price, max_price


def _extract_category(norm: str) -> Tuple[Optional[str], Optional[str]]:
    for cat, subcat, triggers in CATEGORY_RULES:
        for trig in triggers:
            if re.search(rf"\b{re.escape(trig)}\b", norm):
                return cat, subcat
    return None, None


def _extract_from_synonym_map(norm: str, mapping: Dict[str, str]) -> Optional[str]:
    for key in sorted(mapping.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", norm):
            return mapping[key]
    return None


def _extract_brand(norm: str, known_brands: List[str]) -> Optional[str]:
    for brand in sorted(known_brands, key=len, reverse=True):
        if re.search(rf"\b{re.escape(brand.lower())}\b", norm):
            return brand
    return None


def _extract_size(norm: str) -> Optional[str]:
    uk_m = re.search(r"\b(uk\s*\d{1,2})\b", norm, re.I)
    if uk_m:
        return uk_m.group(1).upper().replace(" ", "")
    size_m = re.search(r"\bsize\s+(xs|s|m|l|xl|xxl|queen|king|\d{2})\b", norm, re.I)
    if size_m:
        val = size_m.group(1)
        return val.title() if val.lower() in {"queen", "king"} else val.upper()
    bed_m = re.search(r"\b(queen|king)\b", norm, re.I)
    if bed_m:
        return bed_m.group(1).title()
    return None


def _extract_min_rating(norm: str) -> Optional[float]:
    m = re.search(r"(\d(?:\.\d)?)\s*\+?\s*(?:star|stars|rating)", norm)
    if m:
        val = float(m.group(1))
        if 1.0 <= val <= 5.0:
            return val
    m2 = re.search(r"(?:rating|rated)\s*(?:above|over|>=?|at least)?\s*(\d(?:\.\d)?)", norm)
    if m2:
        val = float(m2.group(1))
        if 1.0 <= val <= 5.0:
            return val
    return None


def _extract_keywords(norm: str, delta: ConstraintState) -> List[str]:
    consumed_words: Set[str] = set()
    for field_val in (delta.color, delta.material, delta.brand, delta.size):
        if field_val:
            consumed_words.update(field_val.lower().split())

    tokens = re.findall(r"[a-z0-9-]+", norm)
    keywords: List[str] = []
    for tok in tokens:
        if tok in STOPWORDS or tok in consumed_words:
            continue
        if re.fullmatch(r"\d+(?:\.\d+)?k?", tok):
            continue
        if tok in POLICY_KEYWORDS:
            continue
        if len(tok) >= 2:
            keywords.append(tok)
    return list(dict.fromkeys(keywords))


def parse_customer_query(
    raw_query: str,
    prior_constraints: Optional[ConstraintState] = None,
    known_brands: Optional[List[str]] = None,
) -> ParsedQuery:
    prior = prior_constraints or ConstraintState()
    brands = known_brands or []

    injection_detected, injection_reason = detect_prompt_injection(raw_query)
    norm = normalize_text(raw_query)

    reset_requested = bool(
        re.search(r"\b(reset|clear filters|clear constraints|start over|new search)\b", norm)
    )

    explicit_ids = [m.upper() for m in re.findall(r"\bRC-[A-Z]{3}-\d{3,4}\b", raw_query, re.I)]

    min_price, max_price = _extract_budget(norm)
    category, subcategory = _extract_category(norm)
    color = _extract_from_synonym_map(norm, COLOR_SYNONYMS)
    material = _extract_from_synonym_map(norm, MATERIAL_SYNONYMS)
    brand = _extract_brand(norm, brands)
    size = _extract_size(norm)
    min_rating = _extract_min_rating(norm)

    in_stock_only: Optional[bool] = None
    is_availability_question = bool(
        re.search(r"\b(?:is|are)\b.{1,50}\b(?:in stock|available)\b", norm)
    )
    if not is_availability_question and not explicit_ids:
        if re.search(
            r"\b(only in stock|in[- ]stock only|available only|only available|ready to ship|show in stock|filter.+in stock)\b",
            norm,
        ):
            in_stock_only = True

    policy_hits = [kw for kw in POLICY_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", norm)]
    policy_query_active = len(policy_hits) > 0

    is_comparison = bool(
        re.search(r"\b(compare|comparison|vs|versus|difference between|better between)\b", norm)
        or len(explicit_ids) >= 2
    )

    is_singular_lookup = bool(
        re.search(
            r"\b(what(?:'s| is) the price|how much is|price of|is the .+ (?:in stock|available|waterproof)|does the .+ have|weight of)\b",
            norm,
        )
    )

    requested_specs: List[str] = []
    for spec_name, spec_terms in SPEC_ATTRIBUTE_KEYWORDS.items():
        if any(re.search(rf"\b{re.escape(t)}", norm) for t in spec_terms):
            requested_specs.append(spec_name)

    sort_preference: Optional[str] = None
    if re.search(r"\b(cheapest|lowest price|affordable|budget)\b", norm):
        sort_preference = "price_asc"
    elif re.search(r"\b(highest rated|best rated|top rated)\b", norm):
        sort_preference = "rating_desc"

    delta = ConstraintState(
        category=category,
        subcategory=subcategory,
        max_price_inr=max_price,
        min_price_inr=min_price,
        color=color,
        material=material,
        brand=brand,
        size=size,
        in_stock_only=in_stock_only,
        min_rating=min_rating,
    )
    delta.keywords = _extract_keywords(norm, delta)

    # Detect whether user switched product category/type cleanly vs refining current search
    category_switched = False
    if reset_requested:
        base = ConstraintState()
    else:
        base = prior.model_copy(deep=True)
        if delta.category and base.category and delta.category != base.category:
            category_switched = True
            base = ConstraintState()
        elif delta.subcategory and base.subcategory and delta.subcategory != base.subcategory:
            category_switched = True
            base = ConstraintState()

    merged = base.model_copy(deep=True)
    if delta.category is not None:
        merged.category = delta.category
    if delta.subcategory is not None:
        merged.subcategory = delta.subcategory
    if delta.max_price_inr is not None:
        merged.max_price_inr = delta.max_price_inr
    if delta.min_price_inr is not None:
        merged.min_price_inr = delta.min_price_inr
    if delta.color is not None:
        merged.color = delta.color
    if delta.material is not None:
        merged.material = delta.material
    if delta.brand is not None:
        merged.brand = delta.brand
    if delta.size is not None:
        merged.size = delta.size
    if delta.in_stock_only is not None:
        merged.in_stock_only = delta.in_stock_only
    if delta.min_rating is not None:
        merged.min_rating = delta.min_rating

    if reset_requested or category_switched:
        merged.keywords = list(delta.keywords)
    else:
        # Preserve prior substantive product keywords when user gives a pure refinement turn
        pure_refinement = (
            delta.category is None
            and delta.subcategory is None
            and not explicit_ids
            and (
                delta.max_price_inr is not None
                or delta.min_price_inr is not None
                or delta.color is not None
                or delta.material is not None
                or delta.brand is not None
                or delta.size is not None
                or delta.in_stock_only is not None
                or delta.min_rating is not None
            )
        )
        if pure_refinement and base.keywords:
            merged.keywords = list(dict.fromkeys([*base.keywords, *delta.keywords]))
        elif delta.keywords:
            merged.keywords = list(delta.keywords)

    has_product_signal = bool(
        merged.category
        or merged.subcategory
        or merged.color
        or merged.material
        or merged.brand
        or merged.max_price_inr is not None
        or merged.min_price_inr is not None
        or explicit_ids
        or (merged.keywords and not policy_query_active)
    )

    if reset_requested and not has_product_signal:
        intent = "reset_constraints"
    elif policy_query_active and not (delta.category or delta.subcategory or delta.color or explicit_ids):
        # Pure policy question (e.g. "Can I return this after 60 days?", "What are shipping charges?")
        intent = "policy_query"
    elif policy_query_active and has_product_signal:
        intent = "mixed_product_and_policy"
    elif is_comparison:
        intent = "product_comparison"
    elif is_singular_lookup or (len(explicit_ids) == 1):
        intent = "product_detail_or_price"
    else:
        intent = "product_search"

    return ParsedQuery(
        raw_query=raw_query,
        normalized_query=norm,
        intent=intent,
        constraints_delta=delta,
        merged_constraints=merged,
        explicit_product_ids=explicit_ids,
        requested_specs=requested_specs,
        policy_query_active=policy_query_active,
        is_comparison=is_comparison,
        is_singular_price_or_detail_lookup=is_singular_lookup,
        sort_preference=sort_preference,
        injection_detected=injection_detected,
        injection_reason=injection_reason,
        reset_requested=reset_requested,
        category_switched=category_switched,
    )
