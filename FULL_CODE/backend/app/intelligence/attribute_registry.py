"""Catalogue-derived AttributeRegistry covering all 158 structured attributes and top-level facts."""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.database.connection import sqlite_session

TOP_LEVEL_FACT_FIELDS: tuple[str, ...] = (
    "price_inr",
    "mrp_inr",
    "discount_inr",
    "stock_status",
    "rating",
    "review_count",
    "brand",
    "category",
    "sub_category",
    "title",
)

_UNIT_BY_KEY_SUFFIX: dict[str, str] = {
    "_w": "w",
    "_ml": "ml",
    "_l": "l",
    "_mah": "mah",
    "_mm": "mm",
    "_cm": "cm",
    "_m": "m",
    "_in": "in",
    "_ft": "ft",
    "_g": "g",
    "_kg": "kg",
    "_min": "min",
    "_hours": "hours",
    "_months": "months",
    "_c": "c",
}

_EXPLICIT_KEY_UNITS: dict[str, str] = {
    "gsm": "gsm",
    "thread_count": "tc",
    "dpi": "dpi",
    "spf": "spf",
    "pieces": "pieces",
    "pack_of": "pack",
    "containers": "containers",
    "slices": "slices",
    "jars": "jars",
    "pages": "pages",
    "sheets": "sheets",
    "wheels": "wheels",
    "ports": "ports",
    "card_slots": "slots",
    "compartments": "compartments",
}

# Curated bilingual (English + Hinglish) linguistic aliases supplementing auto-generated key phrases
_REVIEWED_BILINGUAL_ALIASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "thickness_mm": (
        ("thickness", "how thick", "mat thickness"),
        ("kitni moti", "kitna mota", "motai", "moti hai"),
    ),
    "water_resistant": (
        ("water resistant", "water resistance", "splash proof", "rain resistant"),
        ("paani me chalega", "pani me chalega", "paani se kharab", "geela hone par"),
    ),
    "water_resistance_rating": (
        ("ip rating", "ipx rating", "waterproof rating", "water resistance rating"),
        ("paani rating", "ipx kitna"),
    ),
    "warranty_months": (
        ("warranty", "warranty period", "warranty duration", "brand warranty", "how much warranty"),
        ("kitni warranty", "warranty kitne saal", "warranty kitne mahine", "guarantee"),
    ),
    "care": (
        ("wash care", "care instructions", "washing instructions", "machine washable", "dry clean"),
        ("ghar pe dho sakte", "machine me dho sakte", "kaise dhoye", "dhone ka tarika"),
    ),
    "shoe_compartment": (
        ("shoe compartment", "separate shoe pocket", "shoe pouch"),
        ("jute rakhne ki jagah", "shoe rakhne ka compartment"),
    ),
    "laptop_compartment": (
        ("laptop compartment", "laptop sleeve inside", "padded laptop pocket"),
        ("laptop rakhne ki jagah", "laptop pocket"),
    ),
    "fits_laptop_upto_in": (
        ("laptop size", "fits laptop", "max laptop screen"),
        ("kitne inch ka laptop aayega", "laptop fit hoga"),
    ),
    "connectivity": (
        ("connectivity", "connection type", "bluetooth or wired", "wireless"),
        ("bluetooth hai", "wireless hai", "taar wala"),
    ),
    "bluetooth_version": (
        ("bluetooth version", "bt version"),
        ("konsa bluetooth version",),
    ),
    "paraben_free": (
        ("paraben free", "without parabens", "no parabens"),
        ("paraben toh nahi", "bina paraben"),
    ),
    "sulphate_free": (
        ("sulphate free", "sulfate free", "without sulphates"),
        ("sulphate toh nahi", "bina sulphate"),
    ),
    "bpa_free": (
        ("bpa free", "without bpa"),
        ("bina bpa",),
    ),
    "dishwasher_safe": (
        ("dishwasher safe", "dishwasher friendly"),
        ("dishwasher me dho sakte", "dishwasher me chalega"),
    ),
    "microwave_safe": (
        ("microwave safe", "microwave friendly"),
        ("microwave me rakh sakte", "microwave me chalega"),
    ),
    "induction_compatible": (
        ("induction compatible", "induction base", "works on induction", "induction friendly"),
        ("induction pe chalega", "induction stove pe"),
    ),
    "noise_cancellation": (
        ("noise cancellation", "active noise cancellation", "anc"),
        ("shor kam karta", "noise cancel hai"),
    ),
    "has_mic": (
        ("microphone", "with mic", "built-in mic", "calling mic"),
        ("mic hai", "baat kar sakte", "call pe baat"),
    ),
    "battery_life_hours": (
        ("battery life", "playback time", "battery backup", "hours of battery"),
        ("battery kitni chalti", "kitne ghante chalega", "backup kitna"),
    ),
    "runtime_min": (
        ("runtime", "cordless runtime", "running time in minutes"),
        ("kitne minute chalta", "charge hoke kitna chalega"),
    ),
    "capacity_mah": (
        ("battery capacity", "mah capacity", "power bank capacity"),
        ("kitne mah", "mah kitna"),
    ),
    "capacity_l": (
        ("capacity in litres", "litre capacity", "volume in liters"),
        ("kitne litre", "kitni capacity"),
    ),
    "capacity_ml": (
        ("bottle capacity", "ml capacity", "capacity in ml"),
        ("kitne ml ki bottle",),
    ),
    "volume_ml": (
        ("net volume", "volume in ml", "bottle size ml"),
        ("kitne ml ka", "quantity ml"),
    ),
    "output_w": (
        ("power output", "charging wattage", "output wattage", "output watt", "speaker output watts"),
        ("kitne watt ka output", "charging speed watt"),
    ),
    "wattage_w": (
        ("power consumption", "appliance wattage", "rated wattage"),
        ("kitne watt ka hai", "bijli kitni lega"),
    ),
    "weight_g": (
        ("weight in grams", "product weight", "how heavy"),
        ("kitna bhari", "kitna bhaari", "wazan kitna", "kitne gram"),
    ),
    "weight_kg": (
        ("weight in kg", "dumbbell weight"),
        ("kitne kilo", "kitne kg ka", "wazan"),
    ),
    "colour": (
        ("colour", "color", "shade"),
        ("konsa rang", "kaunsa colour", "rang"),
    ),
    "material": (
        ("material", "fabric", "cloth", "made of"),
        ("kis cheez ka bana", "kapda konsa", "kaunsa material"),
    ),
    "sizes": (
        ("available sizes", "size chart", "size options"),
        ("konse size", "size milega", "kitna bada size"),
    ),
    "bed_size": (
        ("bed size", "mattress size"),
        ("king ya queen", "bed ka size"),
    ),
    "blouse_piece": (
        ("blouse piece", "unstitched blouse", "includes blouse"),
        ("blouse piece sath me", "blouse hai kya"),
    ),
    "hooded": (
        ("hooded", "with hood", "hoodie cap"),
        ("hood hai", "topi wali"),
    ),
    "zip_pockets": (
        ("zip pockets", "zipper pockets"),
        ("chain wali jeb", "zip pocket hai"),
    ),
    "rain_cover": (
        ("rain cover", "waterproof cover included"),
        ("baarish ka cover", "rain cover sath me"),
    ),
    "rfid_blocking": (
        ("rfid blocking", "rfid protection"),
        ("rfid safe hai",),
    ),
    "wheels": (
        ("number of wheels", "spinner wheels"),
        ("kitne chakke", "kitne wheels"),
    ),
    "lock_type": (
        ("lock type", "tsa lock", "number lock"),
        ("konsa lock", "tala konsa"),
    ),
    "shell": (
        ("shell type", "hard or soft shell", "casing"),
        ("hard shell ya soft",),
    ),
    "spf": (
        ("spf", "sun protection factor", "spf level"),
        ("kitna spf",),
    ),
    "pa_rating": (
        ("pa rating", "uva protection rating"),
        ("pa plus kitna",),
    ),
    "key_ingredient": (
        ("key ingredient", "main ingredient", "active ingredient"),
        ("isme kya dala hai", "main ingredient kya"),
    ),
    "skin_type": (
        ("skin type", "suitable skin"),
        ("konsi skin ke liye", "oily skin pe chalega"),
    ),
    "hair_type": (
        ("hair type", "suitable hair"),
        ("konse baalon ke liye",),
    ),
    "pieces": (
        ("number of pieces", "piece count"),
        ("kitne piece", "kitne tukde"),
    ),
    "pack_of": (
        ("pack size", "pack of", "units in pack", "pack quantity"),
        ("kitne ka pack", "pack me kitne"),
    ),
    "max_temp_c": (
        ("max temp", "maximum temperature", "max temperature", "temperature setting"),
        ("kitna garam hota", "max temperature kitna"),
    ),
    "containers": (
        ("number of containers", "inner boxes"),
        ("kitne dabbe", "lunch box me kitne container"),
    ),
    "auto_shutoff": (
        ("auto shutoff", "auto cut off", "automatic shut-off"),
        ("apne aap band", "auto cut hai"),
    ),
    "non_sticky": (
        ("non sticky", "non greasy"),
        ("chipchipa toh nahi",),
    ),
    "non_toxic": (
        ("non toxic", "child safe"),
        ("bacchon ke liye safe",),
    ),
    "anti_slip": (
        ("anti slip", "non slip", "skid resistant"),
        ("phisalta toh nahi", "grip kaisi"),
    ),
    "airtight": (
        ("airtight", "air tight"),
        ("hawa toh nahi jayegi",),
    ),
    "leak_proof": (
        ("leak proof", "spill proof", "leakproof"),
        ("leak toh nahi karega",),
    ),
    "insulated": (
        ("insulated", "thermal", "keeps hot or cold"),
        ("garam thanda rakhega", "insulated hai"),
    ),
    "blackout": (
        ("blackout", "room darkening", "blocks light"),
        ("dhoop rokega", "blackout hai"),
    ),
    "backlit": (
        ("backlit", "keyboard backlight", "illuminated keys"),
        ("light jalti hai", "backlit hai"),
    ),
    "braided": (
        ("braided", "nylon braided cable"),
        ("braided taar",),
    ),
    "cordless": (
        ("cordless", "rechargeable cordless"),
        ("bina taar",),
    ),
    "foldable": (
        ("foldable", "folding handle"),
        ("fold hota hai",),
    ),
    "rechargeable": (
        ("rechargeable",),
        ("charge hota hai",),
    ),
    "diameter_cm": (
        ("diameter", "pan size cm"),
        ("kitna chauda", "kitne cm ka"),
    ),
    "sweep_mm": (
        ("fan sweep", "blade sweep mm"),
        ("pankhe ka sweep",),
    ),
}

# Related-but-distinct groups ensuring category-specific attribute selection without conflation
_RELATED_GROUPS: tuple[tuple[str, ...], ...] = (
    ("output_w", "wattage_w"),
    ("capacity_l", "capacity_ml", "volume_ml", "capacity_mah"),
    ("material", "upper_material", "sole_material", "blade_material", "handle_material", "plate_material"),
    ("water_resistant", "water_resistance_rating"),
    ("weight_g", "weight_kg"),
    ("length_m", "cable_length_m", "saree_length_m", "range_m", "length_cm", "length_ft", "length"),
    ("thickness_mm", "sweep_mm", "tip_mm"),
    ("diameter_cm", "height_cm", "length_cm"),
    ("battery_life_hours", "runtime_min", "capacity_mah"),
    ("pieces", "pack_of", "containers"),
    ("sizes", "bed_size", "luggage_size", "paper_size", "bat_size", "ball_size"),
)


@dataclass(frozen=True)
class AttributeSpec:
    """Complete metadata entry for one of the 158 official structured attributes."""

    key: str
    value_types: tuple[str, ...]
    populated_count: int
    applicable_categories: tuple[str, ...]
    applicable_sub_categories: tuple[str, ...]
    observed_unit: str | None
    english_aliases: tuple[str, ...]
    hinglish_aliases: tuple[str, ...]
    related_distinct_keys: tuple[str, ...]
    supported_operators: tuple[str, ...]
    missing_value_semantics: str
    sample_values: tuple[Any, ...]


class AttributeRegistry:
    """Catalogue-derived registry of all 158 attribute keys and top-level product fields."""

    def __init__(self, specs: dict[str, AttributeSpec]) -> None:
        self._specs = specs
        self._alias_to_keys: dict[str, list[str]] = defaultdict(list)
        for key, spec in sorted(specs.items()):
            for alias in (key, key.replace("_", " ")) + spec.english_aliases + spec.hinglish_aliases:
                norm_al = " ".join(alias.lower().strip().split())
                if norm_al and key not in self._alias_to_keys[norm_al]:
                    self._alias_to_keys[norm_al].append(key)

        # Pre-sort multi-word and single-word aliases longest-first for deterministic span matching
        self._sorted_aliases: list[tuple[str, list[str]]] = sorted(
            self._alias_to_keys.items(),
            key=lambda kv: (-len(kv[0].split()), -len(kv[0]), kv[0]),
        )

    @property
    def specs(self) -> dict[str, AttributeSpec]:
        return self._specs

    @property
    def sorted_aliases(self) -> list[tuple[str, list[str]]]:
        return self._sorted_aliases

    def get(self, key: str) -> AttributeSpec | None:
        return self._specs.get(key)

    def is_valid_field(self, field_name: str) -> bool:
        return field_name in TOP_LEVEL_FACT_FIELDS or field_name in self._specs

    def select_for_taxonomy(
        self,
        candidate_keys: list[str],
        *,
        category: str | None = None,
        sub_category: str | None = None,
    ) -> list[str]:
        """Disambiguate related attributes using the product's actual category or sub-category."""
        if len(candidate_keys) <= 1:
            return candidate_keys
        if sub_category:
            sub_low = sub_category.lower()
            matched_sub = [
                k
                for k in candidate_keys
                if k in self._specs
                and any(s.lower() == sub_low for s in self._specs[k].applicable_sub_categories)
            ]
            if matched_sub:
                return matched_sub
        if category:
            cat_low = category.lower()
            matched_cat = [
                k
                for k in candidate_keys
                if k in self._specs
                and any(c.lower() == cat_low for c in self._specs[k].applicable_categories)
            ]
            if matched_cat:
                return matched_cat
        return candidate_keys

    def stats(self) -> dict[str, Any]:
        bool_keys = sum(1 for s in self._specs.values() if "bool" in s.value_types)
        num_keys = sum(1 for s in self._specs.values() if "int" in s.value_types or "float" in s.value_types)
        str_keys = sum(1 for s in self._specs.values() if "str" in s.value_types)
        list_keys = sum(1 for s in self._specs.values() if "list" in s.value_types)
        unit_keys = sum(1 for s in self._specs.values() if s.observed_unit is not None)
        return {
            "total_attribute_keys": len(self._specs),
            "top_level_fact_fields": len(TOP_LEVEL_FACT_FIELDS),
            "boolean_keys": bool_keys,
            "numeric_keys": num_keys,
            "string_keys": str_keys,
            "list_keys": list_keys,
            "unit_bearing_keys": unit_keys,
            "total_indexed_aliases": len(self._sorted_aliases),
        }

    @classmethod
    def build_from_sqlite(cls, db_path: Path) -> AttributeRegistry:
        related_lookup: dict[str, tuple[str, ...]] = {}
        for grp in _RELATED_GROUPS:
            for member in grp:
                related_lookup[member] = tuple(x for x in grp if x != member)

        with sqlite_session(db_path, readonly=True) as conn:
            rows = conn.execute(
                """
                SELECT pa.attr_key, pa.value_type, p.category, p.sub_category, pa.json_value
                FROM product_attributes pa
                JOIN products p ON p.product_id = pa.product_id
                """
            ).fetchall()

        key_types: dict[str, set[str]] = defaultdict(set)
        key_counts: dict[str, int] = defaultdict(int)
        key_cats: dict[str, set[str]] = defaultdict(set)
        key_subcats: dict[str, set[str]] = defaultdict(set)
        key_samples: dict[str, list[Any]] = defaultdict(list)

        for r in rows:
            ak = r["attr_key"]
            key_counts[ak] += 1
            key_types[ak].add(r["value_type"])
            key_cats[ak].add(r["category"])
            key_subcats[ak].add(r["sub_category"])
            if len(key_samples[ak]) < 6:
                val = json.loads(r["json_value"])
                if val not in key_samples[ak]:
                    key_samples[ak].append(val)

        specs: dict[str, AttributeSpec] = {}
        for ak in sorted(key_counts):
            vtypes = tuple(sorted(key_types[ak]))
            unit: str | None = _EXPLICIT_KEY_UNITS.get(ak)
            if unit is None:
                for suf, u_name in _UNIT_BY_KEY_SUFFIX.items():
                    if ak.endswith(suf):
                        unit = u_name
                        break

            # Auto-derive natural English phrase (strip trailing unit token e.g. 'thickness_mm' -> 'thickness')
            human = ak.replace("_", " ")
            auto_eng = [human]
            if unit and ak.endswith(f"_{unit}"):
                stem = ak[: -(len(unit) + 1)].replace("_", " ")
                if len(stem) >= 4 and stem not in ("length", "range", "power", "scale"):
                    auto_eng.append(stem)

            rev_eng, rev_hing = _REVIEWED_BILINGUAL_ALIASES.get(ak, ((), ()))
            eng_aliases = tuple(dict.fromkeys(auto_eng + list(rev_eng)))
            hing_aliases = tuple(dict.fromkeys(rev_hing))

            ops: list[str] = []
            if "list" in vtypes:
                ops.extend(["contains", "eq"])
            if "bool" in vtypes or "str" in vtypes:
                if "eq" not in ops:
                    ops.append("eq")
            if "int" in vtypes or "float" in vtypes:
                for num_op in ("eq", "gt", "gte", "lt", "lte"):
                    if num_op not in ops:
                        ops.append(num_op)
            ops.extend(["exists", "missing"])

            missing_sem = (
                "no_brand_warranty_per_policy_3_1"
                if ak == "warranty_months"
                else "unknown_not_false"
            )

            specs[ak] = AttributeSpec(
                key=ak,
                value_types=vtypes,
                populated_count=key_counts[ak],
                applicable_categories=tuple(sorted(key_cats[ak])),
                applicable_sub_categories=tuple(sorted(key_subcats[ak])),
                observed_unit=unit,
                english_aliases=eng_aliases,
                hinglish_aliases=hing_aliases,
                related_distinct_keys=related_lookup.get(ak, ()),
                supported_operators=tuple(ops),
                missing_value_semantics=missing_sem,
                sample_values=tuple(key_samples[ak]),
            )

        return cls(specs)


_REGISTRY_CACHE: dict[str, AttributeRegistry] = {}
_REG_LOCK = threading.Lock()


def get_cached_attribute_registry(db_path: Path) -> AttributeRegistry:
    key = str(db_path.resolve())
    if key not in _REGISTRY_CACHE:
        with _REG_LOCK:
            if key not in _REGISTRY_CACHE:
                _REGISTRY_CACHE[key] = AttributeRegistry.build_from_sqlite(db_path)
    return _REGISTRY_CACHE[key]


def invalidate_attribute_registry_cache(db_path: Path | None = None) -> int:
    """Evict cached AttributeRegistry entries after sandbox catalogue mutations."""
    with _REG_LOCK:
        if db_path is None:
            n = len(_REGISTRY_CACHE)
            _REGISTRY_CACHE.clear()
            return n
        target = str(db_path.resolve())
        existed = _REGISTRY_CACHE.pop(target, None)
        return 1 if existed is not None else 0
