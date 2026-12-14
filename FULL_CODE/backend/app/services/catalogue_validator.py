"""Comprehensive validator for the official Saffron Retail Group catalogue."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.schemas.catalogue import (
    AttributeValueState,
    CatalogueProduct,
    StockStatus,
    classify_attribute_value,
    detect_python_value_type,
)


@dataclass
class CatalogueValidationReport:
    """Detailed validation summary without silently repairing official values."""

    total_records: int
    unique_product_ids: int
    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    missing_rating_count: int = 0
    zero_review_count: int = 0
    unrated_with_nonzero_reviews: list[str] = field(default_factory=list)
    rated_with_zero_reviews: list[str] = field(default_factory=list)
    stock_status_counts: dict[str, int] = field(default_factory=dict)
    category_counts: dict[str, int] = field(default_factory=dict)
    sub_category_counts: dict[str, int] = field(default_factory=dict)
    attribute_state_counts: dict[str, int] = field(default_factory=dict)
    attribute_type_counts: dict[str, int] = field(default_factory=dict)
    missing_attribute_slots_across_keys: int = 0
    null_attribute_entries: int = 0
    duplicate_title_group_count: int = 0
    duplicate_title_product_count: int = 0
    duplicate_title_groups: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_records": self.total_records,
            "unique_product_ids": self.unique_product_ids,
            "is_valid": self.is_valid,
            "error_count": len(self.errors),
            "errors": self.errors,
            "warning_count": len(self.warnings),
            "warnings": self.warnings,
            "missing_rating_count": self.missing_rating_count,
            "zero_review_count": self.zero_review_count,
            "unrated_with_nonzero_reviews": self.unrated_with_nonzero_reviews,
            "rated_with_zero_reviews": self.rated_with_zero_reviews,
            "stock_status_counts": self.stock_status_counts,
            "category_counts": self.category_counts,
            "sub_category_counts": self.sub_category_counts,
            "attribute_state_counts": self.attribute_state_counts,
            "attribute_type_counts": self.attribute_type_counts,
            "missing_attribute_slots_across_keys": self.missing_attribute_slots_across_keys,
            "null_attribute_entries": self.null_attribute_entries,
            "duplicate_title_group_count": self.duplicate_title_group_count,
            "duplicate_title_product_count": self.duplicate_title_product_count,
            "duplicate_title_groups": self.duplicate_title_groups,
        }


class CatalogueValidator:
    """Domain validator verifying uniqueness, prices, ratings, attributes, and variant preservation."""

    def validate(self, products: list[CatalogueProduct]) -> CatalogueValidationReport:
        errors: list[str] = []
        warnings: list[str] = []

        if not products:
            return CatalogueValidationReport(
                total_records=0,
                unique_product_ids=0,
                is_valid=False,
                errors=["Catalogue contains zero products."],
            )

        seen_ids: set[str] = set()
        duplicate_ids: list[str] = []
        stock_counter: Counter[str] = Counter()
        category_counter: Counter[str] = Counter()
        sub_category_counter: Counter[str] = Counter()
        attr_state_counter: Counter[str] = Counter()
        attr_type_counter: Counter[str] = Counter()
        all_attr_keys: set[str] = set()
        by_title: dict[str, list[CatalogueProduct]] = defaultdict(list)

        missing_ratings = 0
        zero_reviews = 0
        unrated_nonzero_reviews: list[str] = []
        rated_zero_reviews: list[str] = []
        null_attr_entries = 0

        for p in products:
            if p.product_id in seen_ids:
                duplicate_ids.append(p.product_id)
            seen_ids.add(p.product_id)

            if p.price_inr <= 0:
                errors.append(f"{p.product_id}: invalid price_inr {p.price_inr}")
            if p.mrp_inr <= 0:
                errors.append(f"{p.product_id}: invalid mrp_inr {p.mrp_inr}")
            if p.mrp_inr < p.price_inr:
                errors.append(f"{p.product_id}: mrp_inr ({p.mrp_inr}) < price_inr ({p.price_inr})")
            if p.stock_status not in StockStatus:
                errors.append(f"{p.product_id}: invalid stock_status {p.stock_status!r}")
            if p.review_count < 0:
                errors.append(f"{p.product_id}: negative review_count {p.review_count}")

            if p.rating is None:
                missing_ratings += 1
                if p.review_count > 0:
                    unrated_nonzero_reviews.append(p.product_id)
                    warnings.append(
                        f"{p.product_id}: rating is null while review_count is {p.review_count}."
                    )
            else:
                if not (1.0 <= p.rating <= 5.0):
                    errors.append(f"{p.product_id}: rating {p.rating} outside [1.0, 5.0]")
                if p.review_count == 0:
                    rated_zero_reviews.append(p.product_id)
                    warnings.append(
                        f"{p.product_id}: rating is {p.rating} while review_count is 0."
                    )

            if p.review_count == 0:
                zero_reviews += 1

            stock_counter[p.stock_status.value] += 1
            category_counter[p.category] += 1
            sub_category_counter[p.sub_category] += 1
            by_title[p.title].append(p)

            for ak, av in p.attributes.items():
                all_attr_keys.add(ak)
                state = classify_attribute_value(present=True, value=av)
                vtype = detect_python_value_type(av)
                attr_state_counter[state.value] += 1
                attr_type_counter[vtype] += 1
                if state == AttributeValueState.NULL:
                    null_attr_entries += 1

        if duplicate_ids:
            errors.append(f"Duplicate product_ids detected: {sorted(set(duplicate_ids))[:10]}")

        total_present_attrs = sum(len(p.attributes) for p in products)
        missing_slots = len(products) * len(all_attr_keys) - total_present_attrs
        attr_state_counter[AttributeValueState.MISSING.value] = missing_slots

        duplicate_title_groups: list[dict[str, Any]] = []
        duplicate_title_product_count = 0
        for title, group in sorted(by_title.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if len(group) <= 1:
                continue
            duplicate_title_product_count += len(group)
            # Determine which fields or attributes distinguish the variants
            attr_keys_union = sorted({k for item in group for k in item.attributes})
            differing_attr_keys = [
                k
                for k in attr_keys_union
                if len({repr((k in item.attributes, item.attributes.get(k))) for item in group}) > 1
            ]
            differing_top_fields = [
                fname
                for fname in ("price_inr", "mrp_inr", "stock_status", "brand", "sub_category")
                if len({getattr(item, fname) for item in group}) > 1
            ]
            if not differing_attr_keys and not differing_top_fields:
                warnings.append(
                    f"Duplicate title {title!r} has {len(group)} SKUs with identical attributes and pricing."
                )
            duplicate_title_groups.append(
                {
                    "title": title,
                    "count": len(group),
                    "product_ids": [item.product_id for item in group],
                    "differing_attributes": differing_attr_keys,
                    "differing_top_fields": differing_top_fields,
                }
            )

        return CatalogueValidationReport(
            total_records=len(products),
            unique_product_ids=len(seen_ids),
            is_valid=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            missing_rating_count=missing_ratings,
            zero_review_count=zero_reviews,
            unrated_with_nonzero_reviews=unrated_nonzero_reviews,
            rated_with_zero_reviews=rated_zero_reviews,
            stock_status_counts=dict(sorted(stock_counter.items())),
            category_counts=dict(sorted(category_counter.items(), key=lambda kv: (-kv[1], kv[0]))),
            sub_category_counts=dict(sorted(sub_category_counter.items(), key=lambda kv: (-kv[1], kv[0]))),
            attribute_state_counts=dict(sorted(attr_state_counter.items())),
            attribute_type_counts=dict(sorted(attr_type_counter.items())),
            missing_attribute_slots_across_keys=missing_slots,
            null_attribute_entries=null_attr_entries,
            duplicate_title_group_count=len(duplicate_title_groups),
            duplicate_title_product_count=duplicate_title_product_count,
            duplicate_title_groups=duplicate_title_groups,
        )
