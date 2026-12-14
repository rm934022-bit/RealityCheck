"""Official Saffron Retail Group catalogue schemas and missing-information semantics."""

from __future__ import annotations

import math
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StockStatus(str, Enum):
    """Official stock statuses permitted in catalogue.csv / catalogue.jsonl."""

    IN_STOCK = "in_stock"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"

    @property
    def is_orderable(self) -> bool:
        """Per Policy Section 2.5: in_stock and low_stock are available; out_of_stock cannot be ordered."""
        return self in (StockStatus.IN_STOCK, StockStatus.LOW_STOCK)


class AttributeValueState(str, Enum):
    """Explicit missing-information vs known-value states for structured attributes."""

    MISSING = "missing"
    NULL = "null"
    BOOLEAN_FALSE = "boolean_false"
    BOOLEAN_TRUE = "boolean_true"
    NUMERIC_ZERO = "numeric_zero"
    NUMERIC_NONZERO = "numeric_nonzero"
    EMPTY_LIST = "empty_list"
    NON_EMPTY_LIST = "non_empty_list"
    EMPTY_STRING = "empty_string"
    KNOWN_STRING = "known_string"


def classify_attribute_value(*, present: bool, value: Any) -> AttributeValueState:
    """Classify an attribute lookup while strictly distinguishing missing, null, false, zero, and empty."""
    if not present:
        return AttributeValueState.MISSING
    if value is None:
        return AttributeValueState.NULL
    if isinstance(value, bool):
        return AttributeValueState.BOOLEAN_TRUE if value else AttributeValueState.BOOLEAN_FALSE
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"Non-finite numeric attribute value: {value!r}")
        return AttributeValueState.NUMERIC_ZERO if value == 0 else AttributeValueState.NUMERIC_NONZERO
    if isinstance(value, list):
        return AttributeValueState.EMPTY_LIST if len(value) == 0 else AttributeValueState.NON_EMPTY_LIST
    if isinstance(value, str):
        return AttributeValueState.EMPTY_STRING if value == "" else AttributeValueState.KNOWN_STRING
    raise TypeError(f"Unsupported attribute value type: {type(value).__name__}")


def detect_python_value_type(value: Any) -> str:
    """Return canonical type tag ('null', 'bool', 'int', 'float', 'str', 'list') preserving bool vs int."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    raise TypeError(f"Unsupported attribute value type: {type(value).__name__}")


class AttributeInspection(BaseModel):
    """Result of inspecting a single attribute key on a product without conflating missing with false."""

    model_config = ConfigDict(extra="forbid")

    key: str
    state: AttributeValueState
    value: Any = None

    @property
    def is_known(self) -> bool:
        """True only when a concrete non-null value exists in the catalogue."""
        return self.state not in (AttributeValueState.MISSING, AttributeValueState.NULL)

    @property
    def is_explicit_false(self) -> bool:
        """True strictly when the catalogue explicitly stores boolean False."""
        return self.state == AttributeValueState.BOOLEAN_FALSE


class WarrantyResolution(BaseModel):
    """Special Policy 3.1 interpretation for warranty_months."""

    model_config = ConfigDict(extra="forbid")

    has_brand_warranty: bool | None
    warranty_months: int | None
    inferred_from_policy: bool
    required_policy_citation: str | None


def _validate_strict_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer, not boolean.")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip() and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise ValueError(f"{field_name} must be an exact integer, got {value!r}.")


def _validate_attr_value_recursive(key: str, value: Any) -> Any:
    """Ensure attribute values preserve exact JSON types without coercing bool/int/float/str/list/None."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Attribute {key!r} has non-finite float {value!r}.")
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                raise ValueError(f"Attribute {key!r} contains nested container inside list.")
            _validate_attr_value_recursive(key, item)
        return value
    if isinstance(value, dict):
        for sub_k, sub_v in value.items():
            if not isinstance(sub_k, str):
                raise ValueError(f"Attribute {key!r} nested key must be str.")
            _validate_attr_value_recursive(f"{key}.{sub_k}", sub_v)
        return value
    raise ValueError(f"Unsupported type {type(value).__name__} in attribute {key!r}.")


class CatalogueProduct(BaseModel):
    """Authoritative product schema matching catalogue.csv and catalogue.jsonl."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    title: str
    brand: str
    category: str
    sub_category: str
    description: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    price_inr: int
    mrp_inr: int
    stock_status: StockStatus
    rating: float | None = None
    review_count: int

    @field_validator("product_id", "title", "brand", "category", "sub_category", "description")
    @classmethod
    def _non_empty_exact_str(cls, value: Any, info) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{info.field_name} must be a non-empty string.")
        if info.field_name == "product_id" and value != value.strip():
            raise ValueError(f"product_id {value!r} must not have leading or trailing whitespace.")
        return value

    @field_validator("price_inr", "mrp_inr", mode="before")
    @classmethod
    def _positive_rupee_int(cls, value: Any, info) -> int:
        parsed = _validate_strict_int(value, info.field_name)
        if parsed <= 0:
            raise ValueError(f"{info.field_name} must be > 0, got {parsed}.")
        return parsed

    @field_validator("review_count", mode="before")
    @classmethod
    def _non_negative_int(cls, value: Any, info) -> int:
        parsed = _validate_strict_int(value, info.field_name)
        if parsed < 0:
            raise ValueError(f"{info.field_name} must be >= 0, got {parsed}.")
        return parsed

    @field_validator("rating", mode="before")
    @classmethod
    def _nullable_rating(cls, value: Any) -> float | None:
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            raise ValueError("rating cannot be a boolean.")
        if isinstance(value, float) and math.isnan(value):
            return None
        parsed = float(value)
        if not math.isfinite(parsed) or not (1.0 <= parsed <= 5.0):
            raise ValueError(f"rating must be between 1.0 and 5.0 when present, got {value!r}.")
        return parsed

    @field_validator("attributes", mode="before")
    @classmethod
    def _preserve_attributes(cls, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError(f"attributes must be a JSON object (dict), got {type(value).__name__}.")
        for k, v in value.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError(f"Invalid attribute key {k!r}.")
            _validate_attr_value_recursive(k, v)
        return value

    @model_validator(mode="after")
    def _check_price_and_rating_consistency(self) -> CatalogueProduct:
        if self.mrp_inr < self.price_inr:
            raise ValueError(
                f"mrp_inr ({self.mrp_inr}) must be >= price_inr ({self.price_inr}) for {self.product_id}."
            )
        return self

    @property
    def discount_inr(self) -> int:
        """Exact rupee discount (MRP - selling price), per Policy Section 7.1."""
        return self.mrp_inr - self.price_inr

    @property
    def is_orderable(self) -> bool:
        """Whether this product can currently be ordered (in_stock or low_stock)."""
        return self.stock_status.is_orderable

    @property
    def is_rated(self) -> bool:
        """Explicit check for rating presence; missing rating is never zero stars."""
        return self.rating is not None

    def inspect_attribute(self, key: str) -> AttributeInspection:
        """Inspect an attribute with explicit missing vs null vs false vs zero semantics."""
        present = key in self.attributes
        val = self.attributes.get(key) if present else None
        state = classify_attribute_value(present=present, value=val)
        return AttributeInspection(key=key, state=state, value=val)

    def resolve_warranty(self) -> WarrantyResolution:
        """Apply Policy Section 3.1 rule for warranty_months without mutating attributes."""
        insp = self.inspect_attribute("warranty_months")
        if insp.state in (AttributeValueState.MISSING, AttributeValueState.NULL):
            return WarrantyResolution(
                has_brand_warranty=False,
                warranty_months=None,
                inferred_from_policy=True,
                required_policy_citation="3.1",
            )
        if isinstance(insp.value, int) and not isinstance(insp.value, bool):
            if insp.value > 0:
                return WarrantyResolution(
                    has_brand_warranty=True,
                    warranty_months=insp.value,
                    inferred_from_policy=False,
                    required_policy_citation=None,
                )
            return WarrantyResolution(
                has_brand_warranty=False,
                warranty_months=0,
                inferred_from_policy=False,
                required_policy_citation=None,
            )
        return WarrantyResolution(
            has_brand_warranty=None,
            warranty_months=None,
            inferred_from_policy=False,
            required_policy_citation=None,
        )
