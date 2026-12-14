"""Catalogue-derived searchable lexicon built directly from authoritative SQLite records."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.database.connection import sqlite_session
from app.retrieval.normalizer import compact_alnum, decompose_camelcase
from app.services.catalogue_loader import extract_product_line

MATERIAL_ATTRIBUTE_KEYS: tuple[str, ...] = (
    "material",
    "upper_material",
    "sole_material",
    "blade_material",
    "handle_material",
    "plate_material",
)


@dataclass(frozen=True)
class ProductLineEntry:
    """Metadata for a catalogue-derived product-line identity."""

    canonical_line: str
    base_line: str
    brands: tuple[str, ...]
    categories: tuple[str, ...]
    sub_categories: tuple[str, ...]
    product_ids: tuple[str, ...]
    aliases: tuple[str, ...]


def generate_entity_aliases(name: str) -> tuple[str, ...]:
    """Produce original, lowercase, CamelCase-decomposed, hyphen-free, and compact aliases."""
    orig = name.strip()
    low = orig.lower()
    decomp = decompose_camelcase(orig).lower()
    space_norm = " ".join(decomp.replace("-", " ").split())
    comp = compact_alnum(orig)
    ordered = list(dict.fromkeys(a for a in (orig, low, decomp, space_norm, comp) if a))
    return tuple(ordered)


@dataclass
class CatalogueLexicon:
    """In-memory lexicon derived strictly from the fixed 5,000-product catalogue."""

    catalogue_sha256: str | None = None
    total_products: int = 0
    products_with_extracted_line: int = 0

    product_ids: set[str] = field(default_factory=set)
    product_id_lower_map: dict[str, str] = field(default_factory=dict)

    brands: tuple[str, ...] = ()
    brand_alias_map: dict[str, str] = field(default_factory=dict)
    brand_categories: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    brand_sub_categories: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    categories: tuple[str, ...] = ()
    category_alias_map: dict[str, str] = field(default_factory=dict)

    sub_categories: tuple[str, ...] = ()
    sub_category_to_category: dict[str, str] = field(default_factory=dict)
    sub_category_alias_map: dict[str, str] = field(default_factory=dict)

    product_lines: dict[str, ProductLineEntry] = field(default_factory=dict)
    product_line_alias_map: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    title_lower_to_ids: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    title_compact_to_ids: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    attribute_keys: tuple[str, ...] = ()
    attribute_values_by_key: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    colours: tuple[str, ...] = ()
    colour_lower_map: dict[str, str] = field(default_factory=dict)
    materials: tuple[str, ...] = ()
    material_lower_map: dict[str, str] = field(default_factory=dict)
    observed_units: tuple[str, ...] = ()

    variant_groups: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    def stats(self) -> dict[str, int]:
        return {
            "total_products": self.total_products,
            "products_with_extracted_line": self.products_with_extracted_line,
            "brands": len(self.brands),
            "brand_aliases": len(self.brand_alias_map),
            "product_lines": len(self.product_lines),
            "product_line_aliases": len(self.product_line_alias_map),
            "distinct_titles": len(self.title_lower_to_ids),
            "categories": len(self.categories),
            "sub_categories": len(self.sub_categories),
            "attribute_keys": len(self.attribute_keys),
            "colours": len(self.colours),
            "materials": len(self.materials),
            "units": len(self.observed_units),
            "variant_groups": len(self.variant_groups),
        }

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "catalogue_sha256": self.catalogue_sha256,
            "stats": self.stats(),
            "brands": list(self.brands),
            "categories": list(self.categories),
            "sub_categories": list(self.sub_categories),
            "colours": list(self.colours),
            "materials": list(self.materials),
            "observed_units": list(self.observed_units),
            "attribute_keys": list(self.attribute_keys),
        }

    @classmethod
    def build_from_sqlite(cls, db_path: Path) -> CatalogueLexicon:
        """Construct the complete lexicon directly from storage/realitycheck.db."""
        lex = cls()
        with sqlite_session(db_path, readonly=True) as conn:
            meta_rows = conn.execute("SELECT meta_key, meta_value FROM dataset_metadata").fetchall()
            meta = {r["meta_key"]: r["meta_value"] for r in meta_rows}
            lex.catalogue_sha256 = meta.get("sha256_catalogue_csv")

            prod_rows = conn.execute(
                "SELECT product_id, title, brand, product_line, base_product_line, "
                "category, sub_category, attributes_json FROM products ORDER BY product_id ASC"
            ).fetchall()

        lex.total_products = len(prod_rows)

        brands_set: set[str] = set()
        cats_set: set[str] = set()
        subcats_set: set[str] = set()
        attr_keys_set: set[str] = set()
        colours_set: set[str] = set()
        materials_set: set[str] = set()
        units_set: set[str] = set()

        line_brands: dict[str, set[str]] = defaultdict(set)
        line_base: dict[str, str] = {}
        line_cats: dict[str, set[str]] = defaultdict(set)
        line_subcats: dict[str, set[str]] = defaultdict(set)
        line_pids: dict[str, list[str]] = defaultdict(list)

        for r in prod_rows:
            pid = r["product_id"]
            title = r["title"]
            brand = r["brand"]
            cat = r["category"]
            sub = r["sub_category"]

            lex.product_ids.add(pid)
            lex.product_id_lower_map[pid.lower()] = pid
            brands_set.add(brand)
            cats_set.add(cat)
            subcats_set.add(sub)
            lex.sub_category_to_category[sub] = cat
            lex.brand_categories[brand].add(cat)
            lex.brand_sub_categories[brand].add(sub)

            lex.title_lower_to_ids[title.strip().lower()].append(pid)
            lex.title_compact_to_ids[compact_alnum(title)].append(pid)

            full_line = r["product_line"]
            base_line = r["base_product_line"]
            if not full_line:
                full_line, base_line = extract_product_line(brand, title)

            if full_line:
                lex.products_with_extracted_line += 1
                vkey = f"{brand}::{full_line}::{sub}"
                lex.variant_groups[vkey].append(pid)

                for line_key in dict.fromkeys(x for x in (full_line, base_line) if x):
                    line_brands[line_key].add(brand)
                    line_base.setdefault(line_key, base_line or line_key)
                    line_cats[line_key].add(cat)
                    line_subcats[line_key].add(sub)
                    line_pids[line_key].append(pid)

            attrs = json.loads(r["attributes_json"])
            for ak, av in attrs.items():
                attr_keys_set.add(ak)
                # Extract unit suffix from attribute key name where present (e.g. wattage_w -> w, capacity_ml -> ml)
                if "_" in ak:
                    suffix = ak.rsplit("_", 1)[1]
                    if suffix in {"w", "ml", "l", "mah", "mm", "cm", "m", "in", "ft", "g", "kg", "min", "hours", "months"}:
                        units_set.add(suffix)
                if ak in ("gsm", "spf", "dpi"):
                    units_set.add(ak)

                if isinstance(av, str) and av.strip():
                    lex.attribute_values_by_key[ak].add(av)
                    if ak == "colour":
                        colours_set.add(av)
                    if ak in MATERIAL_ATTRIBUTE_KEYS:
                        materials_set.add(av)
                elif isinstance(av, list):
                    for item in av:
                        if isinstance(item, str) and item.strip():
                            lex.attribute_values_by_key[ak].add(item)

        lex.brands = tuple(sorted(brands_set))
        for b in lex.brands:
            for alias in generate_entity_aliases(b):
                lex.brand_alias_map[alias.lower()] = b

        lex.categories = tuple(sorted(cats_set))
        for c in lex.categories:
            for alias in generate_entity_aliases(c):
                lex.category_alias_map[alias.lower()] = c

        lex.sub_categories = tuple(sorted(subcats_set))
        for sc in lex.sub_categories:
            for alias in generate_entity_aliases(sc):
                lex.sub_category_alias_map[alias.lower()] = sc
            low_sc = sc.lower()
            if low_sc.endswith("s") and not low_sc.endswith("ss"):
                lex.sub_category_alias_map.setdefault(low_sc[:-1], sc)

        for line_name in sorted(line_pids):
            aliases = generate_entity_aliases(line_name)
            entry = ProductLineEntry(
                canonical_line=line_name,
                base_line=line_base[line_name],
                brands=tuple(sorted(line_brands[line_name])),
                categories=tuple(sorted(line_cats[line_name])),
                sub_categories=tuple(sorted(line_subcats[line_name])),
                product_ids=tuple(line_pids[line_name]),
                aliases=aliases,
            )
            lex.product_lines[line_name] = entry
            for al in aliases:
                al_low = al.lower()
                if line_name not in lex.product_line_alias_map[al_low]:
                    lex.product_line_alias_map[al_low].append(line_name)

        lex.attribute_keys = tuple(sorted(attr_keys_set))
        lex.colours = tuple(sorted(colours_set))
        for col in lex.colours:
            lex.colour_lower_map[col.lower()] = col

        lex.materials = tuple(sorted(materials_set))
        for mat in lex.materials:
            lex.material_lower_map[mat.lower()] = mat

        lex.observed_units = tuple(sorted(units_set | {"pieces", "pack", "tc", "slices", "jars"}))
        return lex
