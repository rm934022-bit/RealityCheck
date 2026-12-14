"""Read-only FastAPI response envelopes and pagination schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalogue import StockStatus
from app.schemas.policy import PolicySection


class ErrorDetail(BaseModel):
    """Structured error body returned on 4xx/5xx responses."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Liveness endpoint response."""

    model_config = ConfigDict(extra="forbid")

    status: str
    app_name: str
    team_name: str
    version: str
    phase: str


class ReadyResponse(BaseModel):
    """Readiness endpoint response verifying SQLite dataset state."""

    model_config = ConfigDict(extra="forbid")

    status: str
    database_ready: bool
    product_count: int
    policy_section_count: int
    policy_version: str | None = None
    catalogue_sha256: str | None = None
    imported_at_utc: str | None = None


class PaginationMeta(BaseModel):
    """Bounded pagination metadata."""

    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    has_more: bool


class ProductOut(BaseModel):
    """Read-only product representation from the authoritative SQLite database."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    title: str
    brand: str
    product_line: str | None = None
    category: str
    sub_category: str
    description: str
    attributes: dict[str, Any]
    price_inr: int
    mrp_inr: int
    discount_inr: int
    stock_status: StockStatus
    is_orderable: bool
    rating: float | None
    review_count: int


class PaginatedProductsResponse(BaseModel):
    """Paginated product listing response."""

    model_config = ConfigDict(extra="forbid")

    items: list[ProductOut]
    pagination: PaginationMeta


class SubCategoryCount(BaseModel):
    """Sub-category product count summary."""

    model_config = ConfigDict(extra="forbid")

    sub_category: str
    product_count: int


class CategorySummary(BaseModel):
    """Category summary with product counts and sub-categories."""

    model_config = ConfigDict(extra="forbid")

    category: str
    product_count: int
    sub_category_count: int
    sub_categories: list[SubCategoryCount]


class CategoriesResponse(BaseModel):
    """Response for GET /api/v1/categories."""

    model_config = ConfigDict(extra="forbid")

    total_categories: int
    total_sub_categories: int
    total_products: int
    categories: list[CategorySummary]


class PolicyListResponse(BaseModel):
    """Response for GET /api/v1/policies."""

    model_config = ConfigDict(extra="forbid")

    policy_version: str | None
    total_sections: int
    parent_section_count: int
    subsection_count: int
    sections: list[PolicySection]
