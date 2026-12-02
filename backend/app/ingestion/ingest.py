from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.app.core.config import get_settings
from backend.app.db.database import get_connection, init_db, utc_now_iso
from backend.app.db.schemas import PolicySectionRecord, ProductRecord


def _load_schema_mapping(mapping_path: Path) -> Dict[str, Any]:
    with mapping_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _pick_field(raw: Dict[str, Any], aliases: List[str], default: Any = None) -> Any:
    lower_map = {k.lower().strip(): k for k in raw.keys()}
    for alias in aliases:
        if alias in raw and raw[alias] not in (None, ""):
            return raw[alias]
        lower_alias = alias.lower()
        if lower_alias in lower_map:
            key = lower_map[lower_alias]
            if raw[key] not in (None, ""):
                return raw[key]
    return default


def _parse_price(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = re.sub(r"[^\d.]", "", str(value or "0"))
    return float(cleaned) if cleaned else 0.0


def _parse_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    cleaned = re.sub(r"[^\d-]", "", str(value))
    return int(cleaned) if cleaned else default


def _parse_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    s = str(value).strip().lower()
    if s in {"true", "1", "yes", "in stock", "available", "instock"}:
        return True
    if s in {"false", "0", "no", "out of stock", "unavailable", "out_of_stock"}:
        return False
    return None


def _parse_size_options(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value).strip()
    if text.startswith("["):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                return [str(v).strip() for v in loaded if str(v).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in re.split(r"[,|;/]", text) if part.strip()]


def _parse_attributes(value: Any, raw: Dict[str, Any], known_keys: set[str]) -> Dict[str, Any]:
    attrs: Dict[str, Any] = {}
    if isinstance(value, dict):
        attrs.update(value)
    elif isinstance(value, str) and value.strip().startswith("{"):
        try:
            loaded = json.loads(value)
            if isinstance(loaded, dict):
                attrs.update(loaded)
        except json.JSONDecodeError:
            pass
    for k, v in raw.items():
        if k.lower().strip() not in known_keys and v not in (None, ""):
            attrs.setdefault(k, v)
    return attrs


def normalize_product(
    raw: Dict[str, Any],
    mapping: Dict[str, Any],
    dataset_source: str,
    is_synthetic: bool,
) -> ProductRecord:
    aliases = mapping["product_field_aliases"]
    known_keys = {alias.lower() for group in aliases.values() for alias in group}

    pid = str(_pick_field(raw, aliases["id"], "")).strip()
    if not pid:
        raise ValueError("Product record missing required ID field.")

    title = str(_pick_field(raw, aliases["title"], "")).strip()
    description = str(_pick_field(raw, aliases["description"], title)).strip()
    category = str(_pick_field(raw, aliases["category"], "Uncategorized")).strip()
    subcategory_val = _pick_field(raw, aliases["subcategory"])
    brand = str(_pick_field(raw, aliases["brand"], "Unbranded")).strip()
    price_inr = _parse_price(_pick_field(raw, aliases["price_inr"], 0))
    currency = str(_pick_field(raw, aliases["currency"], mapping["defaults"]["currency"])).strip()
    stock_qty = max(0, _parse_int(_pick_field(raw, aliases["stock_qty"], 0), 0))
    explicit_in_stock = _parse_bool(_pick_field(raw, aliases["in_stock"]))
    in_stock = explicit_in_stock if explicit_in_stock is not None else (stock_qty > 0)

    raw_rating = _pick_field(raw, aliases["rating"])
    rating = float(raw_rating) if raw_rating not in (None, "") else None
    rating_count = max(0, _parse_int(_pick_field(raw, aliases["rating_count"], 0), 0))

    color_val = _pick_field(raw, aliases["color"])
    material_val = _pick_field(raw, aliases["material"])
    size_options = _parse_size_options(_pick_field(raw, aliases["size_options"]))
    attributes = _parse_attributes(_pick_field(raw, aliases["attributes"]), raw, known_keys)
    image_url = _pick_field(raw, aliases["image_url"])

    return ProductRecord(
        id=pid,
        title=title,
        description=description,
        category=category,
        subcategory=str(subcategory_val).strip() if subcategory_val else None,
        brand=brand,
        price_inr=price_inr,
        currency=currency,
        stock_qty=stock_qty,
        in_stock=in_stock,
        rating=rating,
        rating_count=rating_count,
        color=str(color_val).strip() if color_val else None,
        material=str(material_val).strip() if material_val else None,
        size_options=size_options,
        attributes=attributes,
        image_url=str(image_url).strip() if image_url else None,
        dataset_source=dataset_source,
        is_synthetic=is_synthetic,
    )


def _find_data_file(source_dir: Path, candidates: List[str]) -> Optional[Path]:
    for filename in candidates:
        p = source_dir / filename
        if p.exists() and p.is_file():
            return p
    return None


def load_products_from_dir(
    source_dir: Path,
    mapping: Dict[str, Any],
) -> Tuple[List[ProductRecord], str, bool]:
    product_file = _find_data_file(source_dir, mapping["dataset_files"]["products"])
    if not product_file:
        raise FileNotFoundError(f"No supported product file found in {source_dir}")

    is_dev_dir = "dev" in source_dir.parts
    dataset_source = "SYNTHETIC_DEV_DATASET" if is_dev_dir else f"OFFICIAL_OR_CUSTOM:{product_file.name}"
    is_synthetic = is_dev_dir

    raw_items: List[Dict[str, Any]] = []
    if product_file.suffix.lower() == ".json":
        with product_file.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if isinstance(payload, dict):
            dataset_source = str(payload.get("dataset_label") or dataset_source)
            if "is_synthetic" in payload:
                is_synthetic = bool(payload["is_synthetic"])
            raw_items = payload.get("products") or payload.get("items") or payload.get("data") or []
        elif isinstance(payload, list):
            raw_items = payload
    elif product_file.suffix.lower() == ".csv":
        with product_file.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            raw_items = list(reader)
    else:
        raise ValueError(f"Unsupported product file format: {product_file.suffix}")

    records = [
        normalize_product(item, mapping, dataset_source=dataset_source, is_synthetic=is_synthetic)
        for item in raw_items
    ]
    return records, dataset_source, is_synthetic


def _parse_markdown_policies(md_path: Path, is_demonstration: bool) -> List[PolicySectionRecord]:
    text = md_path.read_text(encoding="utf-8")
    sections: List[PolicySectionRecord] = []
    chunks = re.split(r"^##\s+", text, flags=re.MULTILINE)
    for idx, chunk in enumerate(chunks[1:], start=1):
        lines = [line.strip() for line in chunk.strip().splitlines() if line.strip()]
        if not lines:
            continue
        header = lines[0]
        match = re.match(r"^(POL-[A-Z0-9-]+)\s*[:\-]\s*(.+)$", header)
        section_id = match.group(1) if match else f"POL-MD-{idx:02d}"
        title = match.group(2) if match else header
        content = " ".join(lines[1:])
        sections.append(
            PolicySectionRecord(
                section_id=section_id,
                policy_name="Retail Policy",
                title=title,
                content=content,
                applies_to=["All"],
                source_file=str(md_path),
                is_demonstration=is_demonstration,
            )
        )
    return sections


def load_policies_from_dir(
    source_dir: Path,
    mapping: Dict[str, Any],
) -> Tuple[List[PolicySectionRecord], str, bool]:
    policy_file = _find_data_file(source_dir, mapping["dataset_files"]["policies"])
    if not policy_file:
        return [], "NO_POLICY_FILE", True

    is_dev_dir = "dev" in source_dir.parts
    policy_label = "DEMONSTRATION_POLICY" if is_dev_dir else f"OFFICIAL_OR_CUSTOM:{policy_file.name}"
    is_demo = is_dev_dir

    if policy_file.suffix.lower() == ".json":
        with policy_file.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if isinstance(payload, dict):
            policy_label = str(payload.get("policy_label") or policy_label)
            if "is_demonstration" in payload:
                is_demo = bool(payload["is_demonstration"])
            raw_sections = payload.get("sections") or payload.get("policies") or []
        else:
            raw_sections = payload
        records = [
            PolicySectionRecord(
                section_id=sec["section_id"],
                policy_name=sec.get("policy_name", "Retail Policy"),
                title=sec["title"],
                content=sec["content"],
                applies_to=sec.get("applies_to", ["All"]),
                source_file=sec.get("source_file", str(policy_file.name)),
                is_demonstration=bool(sec.get("is_demonstration", is_demo)),
            )
            for sec in raw_sections
        ]
        return records, policy_label, is_demo

    if policy_file.suffix.lower() == ".md":
        return _parse_markdown_policies(policy_file, is_demo), policy_label, is_demo

    if policy_file.suffix.lower() == ".csv":
        records: List[PolicySectionRecord] = []
        with policy_file.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                records.append(
                    PolicySectionRecord(
                        section_id=row["section_id"],
                        policy_name=row.get("policy_name", "Retail Policy"),
                        title=row["title"],
                        content=row["content"],
                        applies_to=_parse_size_options(row.get("applies_to", "All")),
                        source_file=str(policy_file.name),
                        is_demonstration=is_demo,
                    )
                )
        return records, policy_label, is_demo

    raise ValueError(f"Unsupported policy file format: {policy_file.suffix}")


def ingest_dataset(
    source_dir: Optional[Path] = None,
    db_path: Optional[Path] = None,
    mapping_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Ingest products and policy documents from source_dir into SQLite."""
    settings = get_settings()
    resolved_source = source_dir or settings.resolve_path(settings.data_dir)
    resolved_mapping = mapping_path or settings.resolve_path(settings.schema_mapping_path)
    resolved_db = db_path or settings.resolve_path(settings.sqlite_db_path)

    init_db(resolved_db)
    mapping = _load_schema_mapping(resolved_mapping)

    products, dataset_source, is_synthetic = load_products_from_dir(resolved_source, mapping)
    policies, policy_label, is_demo_policy = load_policies_from_dir(resolved_source, mapping)

    now = utc_now_iso()
    with get_connection(resolved_db) as conn:
        conn.execute("DELETE FROM products_fts;")
        conn.execute("DELETE FROM products;")
        conn.execute("DELETE FROM policy_sections;")

        for p in products:
            attrs_json = json.dumps(p.attributes, ensure_ascii=False)
            sizes_json = json.dumps(p.size_options, ensure_ascii=False)
            attrs_text = " ".join(f"{k} {v}" for k, v in p.attributes.items())

            conn.execute(
                """
                INSERT INTO products (
                    id, title, description, category, subcategory, brand,
                    price_inr, currency, stock_qty, in_stock, rating, rating_count,
                    color, material, size_options_json, attributes_json, image_url,
                    dataset_source, is_synthetic, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p.id,
                    p.title,
                    p.description,
                    p.category,
                    p.subcategory,
                    p.brand,
                    p.price_inr,
                    p.currency,
                    p.stock_qty,
                    1 if p.in_stock else 0,
                    p.rating,
                    p.rating_count,
                    p.color,
                    p.material,
                    sizes_json,
                    attrs_json,
                    p.image_url,
                    p.dataset_source,
                    1 if p.is_synthetic else 0,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO products_fts (
                    id, title, description, category, subcategory, brand,
                    color, material, attributes_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p.id,
                    p.title,
                    p.description,
                    p.category,
                    p.subcategory or "",
                    p.brand,
                    p.color or "",
                    p.material or "",
                    attrs_text,
                ),
            )

        for pol in policies:
            conn.execute(
                """
                INSERT INTO policy_sections (
                    section_id, policy_name, title, content,
                    applies_to_json, source_file, is_demonstration, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pol.section_id,
                    pol.policy_name,
                    pol.title,
                    pol.content,
                    json.dumps(pol.applies_to, ensure_ascii=False),
                    pol.source_file,
                    1 if pol.is_demonstration else 0,
                    now,
                ),
            )

        meta_entries = {
            "dataset_source": dataset_source,
            "is_synthetic": str(is_synthetic).lower(),
            "policy_label": policy_label,
            "is_demonstration_policy": str(is_demo_policy).lower(),
            "product_count": str(len(products)),
            "policy_section_count": str(len(policies)),
            "source_dir": str(resolved_source),
        }
        for k, v in meta_entries.items():
            conn.execute(
                """
                INSERT INTO dataset_metadata (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (k, v, now),
            )

    return {
        "status": "ok",
        "products_ingested": len(products),
        "policies_ingested": len(policies),
        "dataset_source": dataset_source,
        "is_synthetic": is_synthetic,
        "policy_label": policy_label,
        "is_demonstration_policy": is_demo_policy,
        "db_path": str(resolved_db),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="RealityCheck Dataset & Policy Ingestion CLI")
    parser.add_argument("--source", type=str, default=None, help="Directory containing products and policies")
    parser.add_argument("--db", type=str, default=None, help="Target SQLite DB path")
    args = parser.parse_args()

    result = ingest_dataset(
        source_dir=Path(args.source) if args.source else None,
        db_path=Path(args.db) if args.db else None,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
