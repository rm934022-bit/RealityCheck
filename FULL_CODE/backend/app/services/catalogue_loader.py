"""Reusable CatalogueLoader supporting CSV and JSONL ingestion and strict equivalence checking."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import DatasetValidationError
from app.schemas.catalogue import CatalogueProduct

REQUIRED_CSV_COLUMNS: tuple[str, ...] = (
    "product_id",
    "title",
    "brand",
    "category",
    "sub_category",
    "description",
    "attributes",
    "price_inr",
    "mrp_inr",
    "stock_status",
    "rating",
    "review_count",
)

_ETHNIC_LINE_MODIFIERS: frozenset[str] = frozenset({"Weave", "Classic", "Edit", "Luxe", "Plus"})
_MODEL_SERIES_PATTERN = re.compile(r"^(?:[1-9]00|X\d+)$")
_UNIT_TOKENS: frozenset[str] = frozenset(
    {"W", "w", "ml", "ML", "g", "kg", "L", "l", "mm", "cm", "m", "in", "ft", "mAh", "mah", "Pieces", "pcs", "Pack", "min", "GSM", "TC"}
)


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def extract_product_line(brand: str, title: str) -> tuple[str | None, str | None]:
    """Extract (full_product_line, base_product_line) when reliably identifiable after '<brand> '.

    Examples:
      - ('Threadcraft', "Threadcraft TerraDash Boys' Cotton T-Shirt...") -> ('TerraDash', 'TerraDash')
      - ('Pavana', 'Pavana ZephyrFusion 200 2-Slice Pop-Up Toaster - White') -> ('ZephyrFusion 200', 'ZephyrFusion')
      - ('Northline', "Northline Barkha Weave Men's Cotton Blend...") -> ('Barkha Weave', 'Barkha')
      - ('Northline', "Northline Chandni Women's Silk Blend...") -> ('Chandni', 'Chandni')
    """
    prefix = f"{brand} "
    if not title.startswith(prefix):
        return None, None
    remainder = title[len(prefix) :].strip()
    if not remainder:
        return None, None
    tokens = remainder.split()
    base = tokens[0]
    if not base or not base[0].isalpha():
        return None, None
    if len(tokens) >= 2:
        second = tokens[1]
        third = tokens[2] if len(tokens) >= 3 else ""
        if second in _ETHNIC_LINE_MODIFIERS:
            return f"{base} {second}", base
        if _MODEL_SERIES_PATTERN.match(second) and third not in _UNIT_TOKENS:
            return f"{base} {second}", base
    return base, base


def _exact_values_equal(left: Any, right: Any) -> bool:
    """Compare two JSON-like structures requiring identical runtime types (e.g. bool != int)."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        if set(left.keys()) != set(right.keys()):
            return False
        return all(_exact_values_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        if len(left) != len(right):
            return False
        return all(_exact_values_equal(a, b) for a, b in zip(left, right))
    return left == right


@dataclass
class EquivalenceDifference:
    """Single discrepancy between CSV and JSONL representations."""

    product_id: str
    issue_type: str
    field: str | None = None
    csv_value: Any = None
    jsonl_value: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "issue_type": self.issue_type,
            "field": self.field,
            "csv_value": self.csv_value,
            "jsonl_value": self.jsonl_value,
        }


@dataclass
class EquivalenceReport:
    """Summary of comparing authoritative catalogue.csv against catalogue.jsonl."""

    csv_count: int
    jsonl_count: int
    is_equivalent: bool
    order_matches: bool
    only_in_csv: list[str] = field(default_factory=list)
    only_in_jsonl: list[str] = field(default_factory=list)
    differences: list[EquivalenceDifference] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "csv_count": self.csv_count,
            "jsonl_count": self.jsonl_count,
            "is_equivalent": self.is_equivalent,
            "order_matches": self.order_matches,
            "only_in_csv": self.only_in_csv,
            "only_in_jsonl": self.only_in_jsonl,
            "difference_count": len(self.differences),
            "differences": [d.to_dict() for d in self.differences],
        }


class CatalogueLoader:
    """Loader for official Saffron Retail Group catalogue.csv and catalogue.jsonl files."""

    def load_csv(self, csv_path: Path) -> list[CatalogueProduct]:
        """Load and validate products from authoritative catalogue.csv (UTF-8)."""
        if not csv_path.is_file():
            raise DatasetValidationError(
                f"Catalogue CSV file not found: {csv_path}",
                details={"path": str(csv_path)},
            )
        products: list[CatalogueProduct] = []
        seen_ids: dict[str, int] = {}
        try:
            text = csv_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise DatasetValidationError(
                f"Catalogue CSV is not valid UTF-8: {csv_path}",
                details={"error": str(exc)},
            ) from exc

        reader = csv.DictReader(text.splitlines())
        if reader.fieldnames is None:
            raise DatasetValidationError("Catalogue CSV has no header row.")
        missing_cols = [c for c in REQUIRED_CSV_COLUMNS if c not in reader.fieldnames]
        extra_cols = [c for c in reader.fieldnames if c not in REQUIRED_CSV_COLUMNS]
        if missing_cols or extra_cols:
            raise DatasetValidationError(
                "Catalogue CSV header does not match official schema.",
                details={"missing_columns": missing_cols, "unexpected_columns": extra_cols},
            )

        for row_num, row in enumerate(reader, start=2):
            if None in row or any(v is None for k, v in row.items() if k != "rating"):
                raise DatasetValidationError(
                    f"Malformed CSV row at line {row_num}.",
                    details={"line": row_num},
                )
            raw_attrs = row["attributes"]
            try:
                parsed_attrs = json.loads(raw_attrs) if raw_attrs != "" else {}
            except json.JSONDecodeError as exc:
                raise DatasetValidationError(
                    f"Invalid JSON in attributes column at CSV line {row_num}.",
                    details={"line": row_num, "product_id": row.get("product_id"), "error": str(exc)},
                ) from exc

            payload = {
                "product_id": row["product_id"],
                "title": row["title"],
                "brand": row["brand"],
                "category": row["category"],
                "sub_category": row["sub_category"],
                "description": row["description"],
                "attributes": parsed_attrs,
                "price_inr": row["price_inr"],
                "mrp_inr": row["mrp_inr"],
                "stock_status": row["stock_status"],
                "rating": None if row["rating"] == "" else row["rating"],
                "review_count": row["review_count"],
            }
            try:
                product = CatalogueProduct.model_validate(payload)
            except ValidationError as exc:
                raise DatasetValidationError(
                    f"Catalogue CSV validation failed at line {row_num} ({row.get('product_id')}).",
                    details={"line": row_num, "errors": exc.errors()},
                ) from exc

            if product.product_id in seen_ids:
                raise DatasetValidationError(
                    f"Duplicate product_id {product.product_id!r} in CSV at line {row_num} "
                    f"(first seen at line {seen_ids[product.product_id]}).",
                    details={"product_id": product.product_id, "line": row_num},
                )
            seen_ids[product.product_id] = row_num
            products.append(product)

        return products

    def load_jsonl(self, jsonl_path: Path) -> list[CatalogueProduct]:
        """Load and validate products from catalogue.jsonl (UTF-8)."""
        if not jsonl_path.is_file():
            raise DatasetValidationError(
                f"Catalogue JSONL file not found: {jsonl_path}",
                details={"path": str(jsonl_path)},
            )
        try:
            text = jsonl_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise DatasetValidationError(
                f"Catalogue JSONL is not valid UTF-8: {jsonl_path}",
                details={"error": str(exc)},
            ) from exc

        products: list[CatalogueProduct] = []
        seen_ids: dict[str, int] = {}
        for line_num, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                raw_obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DatasetValidationError(
                    f"Invalid JSON at JSONL line {line_num}.",
                    details={"line": line_num, "error": str(exc)},
                ) from exc
            if not isinstance(raw_obj, dict):
                raise DatasetValidationError(
                    f"Expected JSON object at JSONL line {line_num}, got {type(raw_obj).__name__}.",
                    details={"line": line_num},
                )
            # Reject floats masquerading as price_inr/mrp_inr/review_count in JSONL
            for int_field in ("price_inr", "mrp_inr", "review_count"):
                val = raw_obj.get(int_field)
                if isinstance(val, float) or isinstance(val, bool) or not isinstance(val, int):
                    raise DatasetValidationError(
                        f"Field {int_field!r} must be a JSON integer at JSONL line {line_num}.",
                        details={"line": line_num, "field": int_field, "value": val},
                    )
            try:
                product = CatalogueProduct.model_validate(raw_obj)
            except ValidationError as exc:
                raise DatasetValidationError(
                    f"Catalogue JSONL validation failed at line {line_num}.",
                    details={"line": line_num, "errors": exc.errors()},
                ) from exc

            if product.product_id in seen_ids:
                raise DatasetValidationError(
                    f"Duplicate product_id {product.product_id!r} in JSONL at line {line_num} "
                    f"(first seen at line {seen_ids[product.product_id]}).",
                    details={"product_id": product.product_id, "line": line_num},
                )
            seen_ids[product.product_id] = line_num
            products.append(product)

        return products

    def compare_csv_and_jsonl(
        self,
        csv_products: list[CatalogueProduct],
        jsonl_products: list[CatalogueProduct],
    ) -> EquivalenceReport:
        """Verify that catalogue.csv and catalogue.jsonl contain strictly equivalent records."""
        csv_by_id = {p.product_id: p for p in csv_products}
        jsonl_by_id = {p.product_id: p for p in jsonl_products}

        only_in_csv = sorted(set(csv_by_id) - set(jsonl_by_id))
        only_in_jsonl = sorted(set(jsonl_by_id) - set(csv_by_id))
        order_matches = [p.product_id for p in csv_products] == [p.product_id for p in jsonl_products]

        differences: list[EquivalenceDifference] = []
        for pid in only_in_csv:
            differences.append(EquivalenceDifference(product_id=pid, issue_type="missing_in_jsonl"))
        for pid in only_in_jsonl:
            differences.append(EquivalenceDifference(product_id=pid, issue_type="missing_in_csv"))

        scalar_fields = (
            "title",
            "brand",
            "category",
            "sub_category",
            "description",
            "price_inr",
            "mrp_inr",
            "stock_status",
            "rating",
            "review_count",
        )
        for pid in sorted(set(csv_by_id) & set(jsonl_by_id)):
            cp = csv_by_id[pid]
            jp = jsonl_by_id[pid]
            for fname in scalar_fields:
                cval = getattr(cp, fname)
                jval = getattr(jp, fname)
                if not _exact_values_equal(cval, jval):
                    differences.append(
                        EquivalenceDifference(
                            product_id=pid,
                            issue_type="field_mismatch",
                            field=fname,
                            csv_value=cval.value if hasattr(cval, "value") else cval,
                            jsonl_value=jval.value if hasattr(jval, "value") else jval,
                        )
                    )
            if not _exact_values_equal(cp.attributes, jp.attributes):
                differences.append(
                    EquivalenceDifference(
                        product_id=pid,
                        issue_type="attributes_mismatch",
                        field="attributes",
                        csv_value=cp.attributes,
                        jsonl_value=jp.attributes,
                    )
                )

        is_equivalent = (
            len(csv_products) == len(jsonl_products)
            and not only_in_csv
            and not only_in_jsonl
            and not differences
        )
        return EquivalenceReport(
            csv_count=len(csv_products),
            jsonl_count=len(jsonl_products),
            is_equivalent=is_equivalent,
            order_matches=order_matches,
            only_in_csv=only_in_csv,
            only_in_jsonl=only_in_jsonl,
            differences=differences,
        )
