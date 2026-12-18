"""Taxonomy-derived CategoryGate identifying requested product types vs unsupported items."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from app.retrieval.contracts import CategoryGateSignal, ResolvedEntity
from app.retrieval.lexicon import CatalogueLexicon
from app.retrieval.normalizer import CONVERSATIONAL_STOPWORDS, NEGATION_TOKENS, NormalizedQuery

# Derived from the 91 official Saffron Retail subcategories + general bilingual retail head nouns
# Preserves strict product boundaries: earbuds -> Wireless Earbuds ONLY; earphones -> Wired Earphones ONLY;
# running shoes -> Running Shoes ONLY.
_SUBCATEGORY_HEAD_NOUN_RULES: tuple[tuple[re.Pattern[str], tuple[str, ...], str], ...] = (
    # Electronics Accessories
    (re.compile(r"\b(?:wireless\s+earbuds?|earbuds?|tws|airpods?|airdopes?)\b"), ("Wireless Earbuds",), "earbuds"),
    (re.compile(r"\b(?:wired\s+earphones?|earphones?)\b"), ("Wired Earphones",), "earphones"),
    (re.compile(r"\b(?:bluetooth\s+speakers?|speakers?)\b"), ("Bluetooth Speakers",), "speaker"),
    (re.compile(r"\b(?:wall\s+chargers?|fast\s+chargers?|chargers?|adapters?)\b"), ("Chargers",), "charger"),
    (re.compile(r"\b(?:power\s+banks?)\b"), ("Power Banks",), "power bank"),
    (re.compile(r"\b(?:usb[\s\-]?[ac]?\s+cables?|charging\s+cables?|data\s+cables?|cables?)\b"), ("USB Cables",), "cable"),
    (re.compile(r"\b(?:computer\s+mouse|wireless\s+mouse|bluetooth\s+mouse|gaming\s+mouse|mouse)\b"), ("Computer Mouse",), "mouse"),
    (re.compile(r"\b(?:keyboards?)\b"), ("Keyboards",), "keyboard"),
    (re.compile(r"\b(?:mobile\s+stands?|phone\s+stands?|phone\s+holders?)\b"), ("Mobile Stands",), "mobile stand"),
    # Bags & Luggage (checked BEFORE unsupported 'laptop' so 'laptop sleeve'/'laptop bag' pass cleanly!)
    (re.compile(r"\b(?:laptop\s+sleeves?)\b"), ("Laptop Sleeves",), "laptop sleeve"),
    (re.compile(r"\b(?:laptop\s+backpacks?|laptop\s+bags?|backpacks?|rucksacks?)\b"), ("Backpacks",), "backpack"),
    (re.compile(r"\b(?:school\s+bags?)\b"), ("School Bags",), "school bag"),
    (re.compile(r"\b(?:duffel\s+bags?|duffels?|gym\s+bags?|travel\s+bags?)\b"), ("Duffel Bags",), "duffel bag"),
    (re.compile(r"\b(?:trolley\s+bags?|trolleys?|suitcases?|luggage)\b"), ("Trolley Bags",), "trolley bag"),
    (re.compile(r"\b(?:handbags?|sling\s+bags?|tote\s+bags?|clutches?)\b"), ("Handbags",), "handbag"),
    (re.compile(r"\b(?:wallets?|card\s+holders?)\b"), ("Wallets",), "wallet"),
    # Footwear (specific shoe types first, generic 'shoes'/'chappals' later as multi-subcategory)
    (re.compile(r"\b(?:running\s+shoes?)\b"), ("Running Shoes",), "running shoes"),
    (re.compile(r"\b(?:walking\s+shoes?)\b"), ("Walking Shoes",), "walking shoes"),
    (re.compile(r"\b(?:school\s+shoes?)\b"), ("Kids School Shoes",), "school shoes"),
    (re.compile(r"\b(?:formal\s+shoes?|oxford\s+shoes?|derby\s+shoes?|loafers?)\b"), ("Formal Shoes",), "formal shoes"),
    (re.compile(r"\b(?:sneakers?|casual\s+shoes?)\b"), ("Sneakers",), "sneakers"),
    (re.compile(r"\b(?:ethnic\s+footwear|kolhapuris?|juttis?|mojaris?)\b"), ("Ethnic Footwear",), "ethnic footwear"),
    (re.compile(r"\b(?:flip[\s\-]?flops?|slippers?|sliders?)\b"), ("Flip-Flops & Slippers",), "slippers"),
    (re.compile(r"\b(?:sandals?|floaters?)\b"), ("Sandals",), "sandals"),
    (re.compile(r"\b(?:chappals?)\b"), ("Ethnic Footwear", "Flip-Flops & Slippers", "Sandals"), "chappals"),
    # Apparel
    (re.compile(r"\b(?:t[\s\-]?shirts?|tees?)\b"), ("T-Shirts",), "t-shirt"),
    (re.compile(r"(?<!t\-)\b(?:shirts?)\b"), ("Shirts",), "shirt"),
    (re.compile(r"\b(?:kurtis?)\b"), ("Kurtis",), "kurti"),
    (re.compile(r"\b(?:kurtas?)\b"), ("Kurtas",), "kurta"),
    (re.compile(r"\b(?:sarees?|saris?)\b"), ("Sarees",), "saree"),
    (re.compile(r"\b(?:jeans|denims?)\b"), ("Jeans",), "jeans"),
    (re.compile(r"\b(?:jackets?)\b"), ("Jackets",), "jacket"),
    (re.compile(r"\b(?:hoodies?|sweatshirts?)\b"), ("Hoodies & Sweatshirts",), "hoodie"),
    (re.compile(r"\b(?:track\s+pants?|joggers?|lowers?)\b"), ("Track Pants",), "track pants"),
    (re.compile(r"\b(?:kids\s+wear|shorts\s+set)\b"), ("Kids Wear",), "kids wear"),
    # Home & Kitchen
    (re.compile(r"\b(?:bedsheets?|chadars?)\b"), ("Bedsheets",), "bedsheet"),
    (re.compile(r"\b(?:curtains?(?!\s+rods?)|pardas?)\b"), ("Curtains",), "curtain"),
    (re.compile(r"\b(?:cushion\s+covers?)\b"), ("Cushion Covers",), "cushion cover"),
    (re.compile(r"\b(?:dinner\s+sets?)\b"), ("Dinner Sets",), "dinner set"),
    (re.compile(r"\b(?:frying\s+pans?|fry\s+pans?|skillets?)\b"), ("Frying Pans",), "frying pan"),
    (re.compile(r"\b(?:kadais?|kadhais?|woks?)\b"), ("Kadai & Woks",), "kadai"),
    (re.compile(r"\b(?:tawas?|tavas?)\b"), ("Tawa",), "tawa"),
    (re.compile(r"\b(?:pressure\s+cookers?|cookers?)\b"), ("Pressure Cookers",), "pressure cooker"),
    (re.compile(r"\b(?:lunch\s+box(?:es)?|tiffins?)\b"), ("Lunch Boxes",), "lunch box"),
    (re.compile(r"\b(?:storage\s+containers?|container\s+sets?|containers?|dabbas?)\b"), ("Storage Containers",), "storage container"),
    (re.compile(r"\b(?:towels?)\b"), ("Towels",), "towel"),
    (re.compile(r"\b(?:shaker\s+bottles?|shakers?)\b"), ("Shaker Bottles",), "shaker bottle"),
    (re.compile(r"(?<!shaker )\b(?:water\s+bottles?|flasks?|thermos|bottles?)\b"), ("Water Bottles",), "water bottle"),
    # Small Appliances
    (re.compile(r"\b(?:air\s+fryers?)\b"), ("Air Fryers",), "air fryer"),
    (re.compile(r"\b(?:electric\s+kettles?|kettles?)\b"), ("Electric Kettles",), "electric kettle"),
    (re.compile(r"\b(?:ceiling\s+fans?|table\s+fans?|pedestal\s+fans?|fans?|pankhas?)\b"), ("Fans",), "fan"),
    (re.compile(r"\b(?:hand\s+blenders?|blenders?)\b"), ("Hand Blenders",), "hand blender"),
    (re.compile(r"\b(?:induction\s+cooktops?|induction\s+stoves?)\b"), ("Induction Cooktops",), "induction cooktop"),
    (re.compile(r"\b(?:steam\s+irons?|dry\s+irons?|garment\s+irons?)\b"), ("Irons",), "iron"),
    (re.compile(r"\b(?:mixer\s+grinders?|mixers?|mixies)\b"), ("Mixer Grinders",), "mixer grinder"),
    (re.compile(r"\b(?:room\s+heaters?|heaters?)\b"), ("Room Heaters",), "room heater"),
    (re.compile(r"\b(?:sandwich\s+makers?|grillers?)\b"), ("Sandwich Makers",), "sandwich maker"),
    (re.compile(r"\b(?:pop[\s\-]?up\s+toasters?|toasters?)\b"), ("Toasters",), "toaster"),
    # Beauty & Personal Care
    (re.compile(r"\b(?:face\s+wash(?:es)?|cleansers?)\b"), ("Face Wash",), "face wash"),
    (re.compile(r"\b(?:sunscreens?|sunblocks?)\b"), ("Sunscreen",), "sunscreen"),
    (re.compile(r"\b(?:shampoos?)\b"), ("Shampoo",), "shampoo"),
    (re.compile(r"\b(?:hair\s+oils?)\b"), ("Hair Oil",), "hair oil"),
    (re.compile(r"\b(?:body\s+lotions?|moisturisers?|moisturizers?)\b"), ("Body Lotion",), "body lotion"),
    (re.compile(r"\b(?:lip\s+balms?)\b"), ("Lip Balm",), "lip balm"),
    (re.compile(r"\b(?:deodorants?|perfumes?|deos?|fragrances?)\b"), ("Deodorants & Perfumes",), "deodorant"),
    (re.compile(r"\b(?:beard\s+trimmers?|trimmers?)\b"), ("Trimmers",), "trimmer"),
    (re.compile(r"\b(?:hair\s+dryers?|blow\s+dryers?)\b"), ("Hair Dryers",), "hair dryer"),
    (re.compile(r"\b(?:hair\s+straighteners?|flat\s+irons?)\b"), ("Hair Straighteners",), "hair straightener"),
    # Sports & Fitness
    (re.compile(r"\b(?:yoga\s+mats?|exercise\s+mats?|fitness\s+mats?)\b|(?<!door\s)(?<!bath\s)(?<!welcome\s)(?<!table\s)(?<!place\s)(?<!dining\s)(?<!floor\s)(?<!mouse\s)\bmats?\b"), ("Yoga Mats",), "yoga mat"),
    (re.compile(r"\b(?:footballs?|soccer\s+balls?)\b"), ("Footballs",), "football"),
    (re.compile(r"\b(?:cricket\s+bats?|willow\s+bats?|bats?)\b"), ("Cricket Bats",), "cricket bat"),
    (re.compile(r"\b(?:badminton\s+rackets?|badminton\s+racquets?|rackets?|racquets?)\b"), ("Badminton Rackets",), "badminton racket"),
    (re.compile(r"\b(?:dumbbells?)\b"), ("Dumbbells",), "dumbbell"),
    (re.compile(r"\b(?:gym\s+gloves?|workout\s+gloves?|gloves?)\b"), ("Gym Gloves",), "gym gloves"),
    (re.compile(r"\b(?:resistance\s+bands?)\b"), ("Resistance Bands",), "resistance band"),
    (re.compile(r"\b(?:skipping\s+ropes?|jump\s+ropes?)\b"), ("Skipping Ropes",), "skipping rope"),
    # Toys & Games
    (re.compile(r"\b(?:building\s+blocks?|blocks?)\b"), ("Building Blocks",), "building blocks"),
    (re.compile(r"\b(?:jigsaw\s+puzzles?|puzzles?)\b"), ("Jigsaw Puzzles",), "jigsaw puzzle"),
    (re.compile(r"\b(?:board\s+games?|ludo|chess)\b"), ("Board Games",), "board game"),
    (re.compile(r"\b(?:remote\s+control\s+cars?|rc\s+cars?)\b"), ("Remote Control Cars",), "rc car"),
    (re.compile(r"\b(?:soft\s+toys?|plush\s+toys?|teddy)\b"), ("Soft Toys",), "soft toy"),
    (re.compile(r"\b(?:stem\s+kits?|science\s+kits?)\b"), ("STEM Kits",), "stem kit"),
    (re.compile(r"\b(?:art\s+(?:and|&)\s+craft\s+kits?|craft\s+kits?)\b"), ("Art & Craft Kits",), "craft kit"),
    # Stationery & Office
    (re.compile(r"\b(?:fountain\s+pens?|gel\s+pens?|ball\s+pens?|roller\s+pens?|pens?)\b"), ("Pens",), "pen"),
    (re.compile(r"\b(?:colour\s+pencils?|wax\s+crayons?|oil\s+pastels?|sketch\s+pens?|crayons?|pastels?)\b"), ("Colours & Crayons",), "colours & crayons"),
    (re.compile(r"(?<!colour\s)\b(?:pencils?)\b"), ("Pencils",), "pencil"),
    (re.compile(r"\b(?:notebooks?|diaries|diary|registers?)\b"), ("Notebooks",), "notebook"),
    (re.compile(r"\b(?:calculators?)\b"), ("Calculators",), "calculator"),
    (re.compile(r"\b(?:geometry\s+box(?:es)?)\b"), ("Geometry Boxes",), "geometry box"),
    (re.compile(r"\b(?:desk\s+organisers?)\b"), ("Desk Organisers",), "desk organiser"),
    (re.compile(r"\b(?:files?(?!\s+(?:a|an|the|my|your)\s+(?:[\w]+\s+)?(?:claim|complaint|return|refund|warranty))|folders?)\b"), ("Files & Folders",), "files & folders"),
    (re.compile(r"\b(?:sticky\s+notes?)\b"), ("Sticky Notes",), "sticky notes"),
)

_GENERIC_SHOE_RE = re.compile(r"\b(?:shoes?|jutas?|jootas?|joote)\b")
_GENERIC_FOOTWEAR_SUBS: tuple[str, ...] = (
    "Running Shoes",
    "Walking Shoes",
    "Sneakers",
    "Formal Shoes",
    "Kids School Shoes",
)
_GENERIC_HEADPHONE_RE = re.compile(
    r"(?<!wireless\s)(?<!wired\s)(?<!over[\s\-]ear\s)(?<!on[\s\-]ear\s)\b(?:headphones?|headsets?)\b"
)
_GENERIC_HEADPHONE_SUBS: tuple[str, ...] = (
    "Wireless Earbuds",
    "Wired Earphones",
)
_TOP_LEVEL_CATEGORY_SYNONYMS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\b(?:toys?|games?)\b"), "Toys & Games", "toys"),
    (re.compile(r"\b(?:stationery|office\s+supplies)\b"), "Stationery & Office", "stationery"),
    (re.compile(r"\b(?:beauty|personal\s+care|skincare|grooming)\b"), "Beauty & Personal Care", "beauty"),
    (re.compile(r"\b(?:sports|fitness|gym\s+equipment|gym\s+gear)\b"), "Sports & Fitness", "sports"),
    (re.compile(r"\b(?:electronics?\s+accessories|tech\s+accessories)\b"), "Electronics Accessories", "electronics accessories"),
    (re.compile(r"\b(?:small\s+appliances|home\s+appliances|kitchen\s+appliances)\b"), "Small Appliances", "small appliances"),
    (re.compile(r"\b(?:home\s+(?:and|&)\s+kitchen|kitchenware|cookware)\b"), "Home & Kitchen", "home & kitchen"),
    (re.compile(r"\b(?:apparel|clothing|clothes|garments?)\b"), "Apparel", "apparel"),
    (re.compile(r"\bfootwear\b"), "Footwear", "footwear"),
    (re.compile(r"\b(?:bags?\s+(?:and|&)\s+luggage|travel\s+luggage)\b"), "Bags & Luggage", "bags & luggage"),
)
_EXTRA_FUZZY_SINGULARS: tuple[str, ...] = (
    "bottle", "earbud", "earphone", "speaker", "charger", "power bank", "keyboard",
    "backpack", "handbag", "wallet", "suitcase", "shirt", "kurti", "kurta", "saree",
    "jacket", "hoodie", "bedsheet", "curtain", "towel", "toaster", "blender", "kettle",
    "trimmer", "sunscreen", "shampoo", "lotion", "puzzle", "dumbbell", "racket", "football",
)
_LAPTOP_CARRY_CONTEXT_RE = re.compile(
    r"\b(?:backpacks?|bags?|sleeves?|compartments?|pockets?|rucksacks?|folios?|covers?|cases?)\b",
    re.IGNORECASE,
)
_FUZZY_SUBCAT_SKIP_TOKENS: frozenset[str] = (
    CONVERSATIONAL_STOPWORDS
    | NEGATION_TOKENS
    | frozenset(
        {
            "price", "rate", "cost", "mrp", "discount", "stock", "shipping", "delivery", "return", "refund",
            "exchange", "warranty", "cancel", "order", "cod", "cheap", "cheaper", "cheapest", "best",
            "under", "below", "above", "over", "between", "less", "more", "within", "black", "white",
            "blue", "red", "green", "pink", "grey", "navy", "brown", "cotton", "steel", "plastic",
            "leather", "polyester", "free", "worth", "only", "same", "first", "second", "third", "ones",
            "options", "products", "items", "waterproof", "resistant", "compatible", "headphones", "headphone",
        }
    )
)

# Product types explicitly NOT sold by Saffron Retail Group (PACK_README.md Section 2 & 4):
# Phones, laptops/PCs/printers, TVs/large appliances, groceries/food, medicines, jewellery, vehicles/auto gear.
_UNSUPPORTED_DOMAIN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Phones / Smartphones (guarded against 'mobile stand', 'phone stand', 'phone number', 'earphones')
    (
        re.compile(
            r"\b(?:iphones?|smartphones?|redmi\s+note|galaxy\s+s\d+|oneplus|pixel\s+\d+|mobile\s+phones?)\b"
        ),
        "smartphones/phones",
    ),
    (re.compile(r"\bphones?\b(?!\s+(?:stands?|holders?|numbers?|lines?|calls?|support))"), "smartphones/phones"),
    # Laptops, PCs, Tablets, Printers & Ink Cartridges (guarded against laptop bags/sleeves/backpacks)
    (
        re.compile(r"\b(?:macbooks?|chromebooks?|tablets?|ipads?|printers?|cartridges?|toners?|monitors?)\b"),
        "computers/printers",
    ),
    (
        re.compile(r"\blaptops?\b(?!\s+(?:sleeves?|bags?|backpacks?|compartments?|wala|wali|wale))"),
        "laptops",
    ),
    # TVs & Large Appliances
    (
        re.compile(
            r"\b(?:televisions?|smart\s+tvs?|tvs?|refrigerators?|fridges?|washing\s+machines?|air\s+conditioners?|dishwashers?|microwaves?)\b"
        ),
        "tvs/large_appliances",
    ),
    # Groceries & Food (note: kettle descriptions mention 'instant noodles', so gating prevents false kettle hits!)
    (
        re.compile(
            r"\b(?:groceries|grocery|noodles?|maggi|atta|flour|rice|basmati|dal|lentils?|cooking\s+oil|ghee|"
            r"biscuits?|cookies?|chocolates?|milk|paneer|butter|bread|namkeen|chips|masala|spices?|sugar|salt|tea\s+leaves)\b"
        ),
        "groceries/food",
    ),
    # Medicines & Pharmaceuticals
    (
        re.compile(
            r"\b(?:medicines?|paracetamol|crocin|dolo|antibiotics?|cough\s+syrups?|insulin|ointments?|capsules?|pills?)\b"
        ),
        "medicines",
    ),
    (re.compile(r"\bstrips?\b(?=.*(?:crocin|dolo|tablet|medicine|mg))"), "medicines"),
    # Jewellery & Precious Metals
    (
        re.compile(
            r"\b(?:jewellery|jewelry|payals?|anklets?|necklaces?|mangalsutras?|bangles?|bracelets?|"
            r"earrings?|jhumkas?|nose\s+pins?|gold\s+chains?|diamond\s+rings?)\b"
        ),
        "jewellery",
    ),
    # Vehicles & Automotive / Motorcycle Gear
    (
        re.compile(
            r"\b(?:motorcycles?|motorbikes?|bikes?|scooters?|scooty|pulsar|activa|splendor|"
            r"automobiles?|sedans?|suvs?|helmets?|car\s+tyres?|bike\s+tyres?)\b"
        ),
        "vehicles/automotive",
    ),
    (re.compile(r"(?<!remote control )(?<!rc )\bcars?\b"), "vehicles/automotive"),
    # Gaming Consoles, Cameras, Drones & Smartwatches
    (
        re.compile(
            r"\b(?:playstation|ps4|ps5|xbox|nintendo|gaming\s+consoles?|video\s+games?|"
            r"dslr|digital\s+cameras?|drones?|gopro|smartwatch(?:es)?|smart\s+watch(?:es)?|wristwatch(?:es)?|fitness\s+trackers?|fitness\s+bands?)\b"
        ),
        "consoles/cameras/wearables",
    ),
    # Furniture, Drinkware Mugs, Mattresses, Pet Supplies, Musical Instruments & Undergarments
    (
        re.compile(
            r"\b(?:sofas?|couches?|mattresses?|wardrobes?|almirahs?|dining\s+tables?|study\s+tables?|"
            r"coffee\s+tables?|bookshel(?:f|ves)|recliners?|office\s+chairs?|ergonomic\s+chairs?|"
            r"coffee\s+mugs?|tea\s+mugs?|ceramic\s+mugs?|mugs?|"
            r"over[\s\-]ear\s+headphones?|on[\s\-]ear\s+headphones?|gaming\s+headsets?|"
            r"bicycles?|treadmills?|exercise\s+bikes?|"
            r"innerwear|underwear|lingerie|briefs?|boxers?|diapers?|"
            r"pet\s+food|dog\s+food|cat\s+food|guitars?|pianos?|violins?|sunglasses|spectacles)\b"
        ),
        "unsupported_retail_category",
    ),
    (re.compile(r"\bchairs?\b(?!\s+(?:covers?|cushions?))"), "unsupported_retail_category"),
)


class CategoryGate:
    """Evaluates whether a query targets a supported catalogue sub-category, entity, or unsupported domain."""

    def __init__(self, lexicon: CatalogueLexicon) -> None:
        self._lexicon = lexicon
        # Catalogue-derived head nouns & singular forms for generalizable RapidFuzz typo matching
        self._fuzzy_subcat_terms: list[tuple[str, str]] = []
        for sc in sorted(self._lexicon.sub_category_to_category):
            low = sc.lower()
            self._fuzzy_subcat_terms.append((low, sc))
            if low.endswith("s") and not low.endswith("ss") and len(low) > 5:
                self._fuzzy_subcat_terms.append((low[:-1], sc))
            if low == "ethnic footwear":
                self._fuzzy_subcat_terms.append(("kolhapuri", sc))
            elif low == "backpacks":
                self._fuzzy_subcat_terms.append(("rucksack", sc))
            elif low == "lunch boxes":
                self._fuzzy_subcat_terms.append(("tiffin", sc))
            elif low == "electric kettles":
                self._fuzzy_subcat_terms.append(("kettle", sc))
            elif low == "bluetooth speakers":
                self._fuzzy_subcat_terms.append(("speaker", sc))
            elif low == "mixer grinders":
                self._fuzzy_subcat_terms.append(("mixer", sc))
            for singular in _EXTRA_FUZZY_SINGULARS:
                if singular in low and (singular, sc) not in self._fuzzy_subcat_terms:
                    self._fuzzy_subcat_terms.append((singular, sc))

    def evaluate(
        self,
        normalized: NormalizedQuery,
        resolved_entities: list[ResolvedEntity],
    ) -> CategoryGateSignal:
        qtext = normalized.normalized_query
        if not qtext:
            return CategoryGateSignal(
                status="insufficient_evidence",
                confidence_note="Empty normalized query.",
            )

        # Check unsupported product types FIRST (against both normalized_query and lowercase pre-CamelCase unicode_clean
        # so CamelCase names like 'iPhone', 'MacBook', 'OnePlus', 'PlayStation', 'GoPro' match reliably!)
        raw_low = normalized.unicode_clean.lower()
        unsupported_hits: list[str] = []
        for pattern, domain_label in _UNSUPPORTED_DOMAIN_PATTERNS:
            for candidate_text in (qtext, raw_low):
                # Guard 'dishwashers?' / 'microwaves?' when user writes 'dishwasher safe' / 'microwave safe'
                check_text = candidate_text
                if domain_label == "tvs/large_appliances" and "dishwasher safe" in check_text:
                    check_text = check_text.replace("dishwasher safe", "")
                if domain_label == "tvs/large_appliances" and "microwave safe" in check_text:
                    check_text = check_text.replace("microwave safe", "")
                if domain_label == "laptops" and _LAPTOP_CARRY_CONTEXT_RE.search(check_text):
                    continue
                match = pattern.search(check_text)
                if match:
                    hit_str = f"{match.group(0)} ({domain_label})"
                    if hit_str not in unsupported_hits:
                        unsupported_hits.append(hit_str)
                    break

        matched_subs: list[str] = []
        matched_nouns: list[str] = []

        for pattern, subcats, noun_label in _SUBCATEGORY_HEAD_NOUN_RULES:
            if pattern.search(qtext):
                for sc in subcats:
                    if sc not in matched_subs:
                        matched_subs.append(sc)
                if noun_label not in matched_nouns:
                    matched_nouns.append(noun_label)

        # Handle generic 'shoes' / 'headphones' only when no specific shoe/audio subcategory matched
        if not matched_subs and _GENERIC_SHOE_RE.search(qtext):
            matched_subs.extend(_GENERIC_FOOTWEAR_SUBS)
            matched_nouns.append("shoes")

        if not matched_subs and not unsupported_hits and _GENERIC_HEADPHONE_RE.search(qtext):
            matched_subs.extend(_GENERIC_HEADPHONE_SUBS)
            matched_nouns.append("headphones")

        # Handle standalone 'iron' carefully (brand 'Ironnest' or material 'cast iron' != Small Appliances 'Irons')
        if not matched_subs and re.search(r"\birons?\b", qtext):
            if "cast iron" not in qtext and not any(
                e.entity_type == "brand" and e.canonical_value == "Ironnest" for e in resolved_entities
            ):
                matched_subs.append("Irons")
                matched_nouns.append("iron")

        if (
            not matched_subs
            and not unsupported_hits
            and not re.search(r"\bcurtain\s+rods?\b", qtext)
        ):
            entity_spans_low = {
                e.matched_span.lower() for e in resolved_entities if e.entity_type in ("brand", "product_line", "product_id")
            }
            toks = [t for t in normalized.content_tokens if t not in _FUZZY_SUBCAT_SKIP_TOKENS and not t.isdigit()]
            best_score = 0.0
            best_sub: str | None = None
            best_span = ""
            second_score = 0.0
            for win_len in (2, 1):
                for i in range(len(toks) - win_len + 1):
                    cand_span = " ".join(toks[i : i + win_len])
                    if len(cand_span) < 5 or cand_span in entity_spans_low:
                        continue
                    for ref_term, sc in self._fuzzy_subcat_terms:
                        if abs(len(cand_span) - len(ref_term)) > 3:
                            continue
                        sim = float(fuzz.ratio(cand_span, ref_term))
                        if sim >= 80.0 and (cand_span[0] == ref_term[0] or sim >= 90.0):
                            if best_sub is None or sim > best_score:
                                if best_sub is not None and sc != best_sub:
                                    second_score = best_score
                                best_score = sim
                                best_sub = sc
                                best_span = cand_span
                            elif sc != best_sub and sim > second_score:
                                second_score = sim
            if best_sub is not None and (best_score - second_score) >= 3.0:
                matched_subs.append(best_sub)
                matched_nouns.append(best_span)

        # Incorporate resolved brand / product_line taxonomy hints
        entity_brands = [e for e in resolved_entities if e.entity_type == "brand"]
        entity_lines = [e for e in resolved_entities if e.entity_type == "product_line"]
        entity_skus = [e for e in resolved_entities if e.entity_type == "product_id"]

        # If an explicit unsupported product head noun was detected AND no official catalogue brand/line/SKU overrides it
        if unsupported_hits and not (entity_brands or entity_lines or entity_skus):
            return CategoryGateSignal(
                status="unsupported_type",
                matched_categories=[],
                matched_sub_categories=[],
                matched_head_nouns=matched_nouns,
                unsupported_terms=unsupported_hits,
                confidence_note="Query requests an out-of-catalogue product domain with no Saffron Retail brand/SKU.",
            )

        matched_cats = list(
            dict.fromkeys(
                self._lexicon.sub_category_to_category[sc]
                for sc in matched_subs
                if sc in self._lexicon.sub_category_to_category
            )
        )

        # Also check explicit top-level category names (& normalized -> 'and' OR stripped) and category stems
        if not matched_cats:
            for cat in self._lexicon.categories:
                cat_low = cat.lower()
                cat_and = re.sub(r"\s+", " ", cat_low.replace("&", "and")).strip()
                cat_no_amp = re.sub(r"\s+", " ", cat_low.replace("&", " ")).strip()
                if cat_low in qtext or cat_and in qtext or cat_no_amp in qtext:
                    matched_cats.append(cat)
                    matched_nouns.append(cat_low)
        if not matched_cats and not matched_subs and not unsupported_hits:
            for pat, cat_name, noun_lbl in _TOP_LEVEL_CATEGORY_SYNONYMS:
                if cat_name in self._lexicon.categories and pat.search(qtext):
                    if cat_name not in matched_cats:
                        matched_cats.append(cat_name)
                        matched_nouns.append(noun_lbl)

        if len(matched_subs) == 1:
            return CategoryGateSignal(
                status="recognized_category",
                matched_categories=matched_cats,
                matched_sub_categories=matched_subs,
                matched_head_nouns=matched_nouns,
                unsupported_terms=unsupported_hits,
                confidence_note=f"Unambiguously matched sub-category {matched_subs[0]!r}.",
            )

        if len(matched_subs) > 1:
            # Narrow using resolved product_line or brand subcategories if possible
            narrowed = list(matched_subs)
            if entity_lines:
                line_subs: set[str] = set()
                for el in entity_lines:
                    entry = self._lexicon.product_lines.get(el.canonical_value)
                    if entry:
                        line_subs.update(entry.sub_categories)
                overlap = [s for s in narrowed if s in line_subs]
                if overlap:
                    narrowed = overlap
            elif entity_brands:
                brand_subs: set[str] = set()
                for eb in entity_brands:
                    brand_subs.update(self._lexicon.brand_sub_categories.get(eb.canonical_value, set()))
                overlap = [s for s in narrowed if s in brand_subs]
                if overlap:
                    narrowed = overlap

            narrowed_cats = list(
                dict.fromkeys(self._lexicon.sub_category_to_category[s] for s in narrowed)
            )
            status = "recognized_category" if len(narrowed) == 1 else "ambiguous_type"
            return CategoryGateSignal(
                status=status,
                matched_categories=narrowed_cats,
                matched_sub_categories=narrowed,
                matched_head_nouns=matched_nouns,
                unsupported_terms=unsupported_hits,
                confidence_note="Matched multiple candidate sub-categories." if len(narrowed) > 1 else f"Narrowed to {narrowed[0]!r} via entity context.",
            )

        if matched_cats:
            return CategoryGateSignal(
                status="recognized_category",
                matched_categories=matched_cats,
                matched_sub_categories=[],
                matched_head_nouns=matched_nouns,
                unsupported_terms=unsupported_hits,
                confidence_note="Matched top-level catalogue category.",
            )

        if entity_skus or entity_lines or entity_brands:
            inferred_subs: list[str] = []
            inferred_cats: list[str] = []
            for el in entity_lines:
                entry = self._lexicon.product_lines.get(el.canonical_value)
                if entry:
                    for sc in entry.sub_categories:
                        if sc not in inferred_subs:
                            inferred_subs.append(sc)
                    for c in entry.categories:
                        if c not in inferred_cats:
                            inferred_cats.append(c)
            if not inferred_cats:
                for eb in entity_brands:
                    for c in sorted(self._lexicon.brand_categories.get(eb.canonical_value, set())):
                        if c not in inferred_cats:
                            inferred_cats.append(c)
            return CategoryGateSignal(
                status="recognized_entity_only",
                matched_categories=inferred_cats,
                matched_sub_categories=inferred_subs,
                matched_head_nouns=[],
                unsupported_terms=unsupported_hits,
                confidence_note="Recognized Saffron Retail brand/product-line/SKU without explicit product head noun.",
            )

        return CategoryGateSignal(
            status="insufficient_evidence",
            matched_categories=[],
            matched_sub_categories=[],
            matched_head_nouns=[],
            unsupported_terms=unsupported_hits,
            confidence_note="No recognized catalogue sub-category, category, brand, product line, or SKU found.",
        )
