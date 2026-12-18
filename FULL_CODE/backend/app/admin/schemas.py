"""Strict Pydantic v2 schemas for RealityCheck 2.4 Admin Portal & Sandbox Isolation."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.api import ProductOut
from app.schemas.catalogue import StockStatus, _validate_attr_value_recursive, _validate_strict_int

CatalogueMode = Literal["official", "sandbox"]
AdminActionType = Literal[
    "CREATE",
    "UPDATE",
    "STOCK_UPDATE",
    "BULK_STOCK_UPDATE",
    "DELETE",
    "RESTORE",
    "INDEX_REBUILD",
    "SANDBOX_RESET",
]
SyncStateLiteral = Literal["ready", "syncing", "failed", "uninitialized"]

_SKU_PATTERN = re.compile(r"^SKU-[A-Z0-9]{4,16}$")


def _clean_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return " ".join(value.split())


def _clean_attributes(attrs: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(attrs, dict):
        raise ValueError("attributes must be a JSON object.")
    cleaned: dict[str, Any] = {}
    for raw_k, raw_v in attrs.items():
        if not isinstance(raw_k, str) or not raw_k.strip():
            raise ValueError("Attribute key must be a non-empty string.")
        k = raw_k.strip()
        if raw_v is None:
            # Keep absent/unknown semantics instead of coercing null to false/zero
            continue
        cleaned[k] = _validate_attr_value_recursive(k, raw_v)
    return cleaned


class CatalogueModeStatusResponse(BaseModel):
    """Public dataset-isolation status returned by GET /api/v1/mode."""

    model_config = ConfigDict(extra="forbid")

    active_mode: CatalogueMode
    official_immutable: bool = True
    official_checksum_ok: bool
    official_product_count: int
    sandbox_initialized: bool
    sandbox_product_count: int
    sandbox_revision: int
    sandbox_fingerprint: str
    sync_status: SyncStateLiteral
    last_sync_error: str | None = None


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AdminSessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: bool
    configured: bool
    username: str | None = None
    expires_at_utc: str | None = None
    session_token: str | None = None
    sandbox_initialized: bool = False
    sandbox_revision: int = 0
    sync_status: SyncStateLiteral = "uninitialized"


class SandboxSyncStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SyncStateLiteral
    revision: int
    content_fingerprint: str
    product_count: int
    fts5_current: bool
    faiss_current: bool
    fts5_product_count: int
    faiss_vector_count: int
    last_synced_at_utc: str | None = None
    last_sync_duration_ms: float = 0.0
    steps_completed: list[str] = Field(default_factory=list)
    last_error: str | None = None


class CategoryDistributionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    total: int
    in_stock: int
    low_stock: int
    out_of_stock: int


class AdminAuditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: int
    action: AdminActionType
    product_id: str | None = None
    previous_value: dict[str, Any] | None = None
    updated_value: dict[str, Any] | None = None
    timestamp_utc: str
    admin_username: str
    dataset_revision: int
    content_fingerprint: str
    sync_status: SyncStateLiteral
    sync_error: str | None = None
    can_restore: bool = False
    restored_from_audit_id: int | None = None


class AdminDashboardStatsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_products: int
    in_stock_count: int
    low_stock_count: int
    out_of_stock_count: int
    archived_count: int
    category_distribution: list[CategoryDistributionItem]
    recently_modified: list[AdminAuditEntry]
    recent_activity: list[AdminAuditEntry]
    index_sync: SandboxSyncStatus
    sandbox_revision: int
    sandbox_fingerprint: str
    official_checksum_ok: bool
    official_product_count: int
    sandbox_conversations_count: int


class AdminAttributeSchemaItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    value_types: list[str]
    observed_unit: str | None = None
    applicable_categories: list[str]
    applicable_sub_categories: list[str]
    sample_values: list[Any]
    populated_count: int


class AdminSchemaResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[str]
    sub_categories_by_category: dict[str, list[str]]
    brands: list[str]
    stock_statuses: list[str]
    attributes: list[AdminAttributeSchemaItem]


class AdminProductCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str | None = None
    title: str
    brand: str
    category: str
    sub_category: str
    description: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    price_inr: int
    mrp_inr: int
    stock_status: StockStatus = StockStatus.IN_STOCK
    rating: float | None = None
    review_count: int = 0

    @field_validator("product_id", mode="before")
    @classmethod
    def _validate_pid(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("product_id must be a string.")
        cleaned = v.strip().upper()
        if not cleaned:
            return None
        if not _SKU_PATTERN.fullmatch(cleaned):
            raise ValueError("product_id must match pattern SKU-[A-Z0-9]{4,16} (e.g. SKU-SBX12345).")
        return cleaned

    @field_validator("title", "brand", "category", "sub_category", "description")
    @classmethod
    def _validate_text_fields(cls, v: str, info: Any) -> str:
        return _clean_non_empty(v, info.field_name)

    @field_validator("price_inr", "mrp_inr", "review_count", mode="before")
    @classmethod
    def _validate_ints(cls, v: Any, info: Any) -> int:
        return _validate_strict_int(v, info.field_name)

    @field_validator("rating", mode="before")
    @classmethod
    def _validate_rating(cls, v: Any) -> float | None:
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError("rating must be numeric or null, not boolean.")
        num = float(v)
        if not (1.0 <= num <= 5.0):
            raise ValueError("rating must be between 1.0 and 5.0 when provided.")
        return round(num, 2)

    @field_validator("attributes", mode="before")
    @classmethod
    def _validate_attrs(cls, v: Any) -> dict[str, Any]:
        return _clean_attributes(v if v is not None else {})

    @model_validator(mode="after")
    def _check_cross_fields(self) -> AdminProductCreateRequest:
        if self.price_inr <= 0:
            raise ValueError("price_inr must be a positive integer greater than 0.")
        if self.mrp_inr < self.price_inr:
            raise ValueError("mrp_inr must be greater than or equal to price_inr.")
        if self.review_count < 0:
            raise ValueError("review_count must be >= 0.")
        if self.review_count == 0 and self.rating is not None:
            raise ValueError("rating cannot be provided when review_count is 0.")
        return self


class AdminProductUpdateRequest(BaseModel):
    """Full or partial edit of a sandbox product; product_id cannot be mutated."""

    model_config = ConfigDict(extra="forbid")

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

    @field_validator("title", "brand", "category", "sub_category", "description")
    @classmethod
    def _validate_text_fields(cls, v: str, info: Any) -> str:
        return _clean_non_empty(v, info.field_name)

    @field_validator("price_inr", "mrp_inr", "review_count", mode="before")
    @classmethod
    def _validate_ints(cls, v: Any, info: Any) -> int:
        return _validate_strict_int(v, info.field_name)

    @field_validator("rating", mode="before")
    @classmethod
    def _validate_rating(cls, v: Any) -> float | None:
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError("rating must be numeric or null, not boolean.")
        num = float(v)
        if not (1.0 <= num <= 5.0):
            raise ValueError("rating must be between 1.0 and 5.0 when provided.")
        return round(num, 2)

    @field_validator("attributes", mode="before")
    @classmethod
    def _validate_attrs(cls, v: Any) -> dict[str, Any]:
        return _clean_attributes(v if v is not None else {})

    @model_validator(mode="after")
    def _check_cross_fields(self) -> AdminProductUpdateRequest:
        if self.price_inr <= 0:
            raise ValueError("price_inr must be a positive integer greater than 0.")
        if self.mrp_inr < self.price_inr:
            raise ValueError("mrp_inr must be greater than or equal to price_inr.")
        if self.review_count < 0:
            raise ValueError("review_count must be >= 0.")
        if self.review_count == 0 and self.rating is not None:
            raise ValueError("rating cannot be provided when review_count is 0.")
        return self


class AdminStockUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stock_status: StockStatus
    reason: str | None = Field(default=None, max_length=240)


class AdminBulkStockUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_ids: list[str] = Field(min_length=1, max_length=200)
    stock_status: StockStatus
    reason: str | None = Field(default=None, max_length=240)


class AdminProductMutationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: ProductOut | None = None
    deleted_product_id: str | None = None
    updated_count: int = 1
    audit_entry: AdminAuditEntry
    sync_status: SandboxSyncStatus


class AdminAuditListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    items: list[AdminAuditEntry]


class SandboxResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = True
    clear_conversations: bool = False


class SandboxResetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reset_completed: bool
    product_count: int
    sandbox_revision: int
    sandbox_fingerprint: str
    cleared_conversations: bool
    sync_status: SandboxSyncStatus
