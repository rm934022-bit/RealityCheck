from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ProductRecord(BaseModel):
    id: str
    title: str
    description: str
    category: str
    subcategory: Optional[str] = None
    brand: str
    price_inr: float = Field(..., ge=0)
    currency: str = "INR"
    stock_qty: int = Field(..., ge=0)
    in_stock: bool
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    rating_count: int = Field(default=0, ge=0)
    color: Optional[str] = None
    material: Optional[str] = None
    size_options: List[str] = Field(default_factory=list)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    image_url: Optional[str] = None
    dataset_source: str = "SYNTHETIC_DEV_DATASET"
    is_synthetic: bool = True


class PolicySectionRecord(BaseModel):
    section_id: str
    policy_name: str
    title: str
    content: str
    applies_to: List[str] = Field(default_factory=list)
    source_file: str
    is_demonstration: bool = True


class ConstraintState(BaseModel):
    category: Optional[str] = None
    subcategory: Optional[str] = None
    max_price_inr: Optional[float] = None
    min_price_inr: Optional[float] = None
    color: Optional[str] = None
    material: Optional[str] = None
    brand: Optional[str] = None
    size: Optional[str] = None
    in_stock_only: Optional[bool] = None
    min_rating: Optional[float] = None
    keywords: List[str] = Field(default_factory=list)


class ProductClaim(BaseModel):
    product_id: str
    field: str
    claimed_value: Any


class GroundedModelOutput(BaseModel):
    response_type: Literal["verified_answer", "clarification", "refusal"]
    product_ids: List[str] = Field(default_factory=list)
    claims: List[ProductClaim] = Field(default_factory=list)
    policy_refs: List[str] = Field(default_factory=list)
    answer_text: str
    clarification_options: List[str] = Field(default_factory=list)
    refusal_reason: Optional[str] = None


class EvidenceProductItem(BaseModel):
    product_id: str
    title: str
    brand: str
    category: str
    verified_price_inr: float
    currency: str = "INR"
    stock_qty: int
    in_stock: bool
    rating: Optional[float] = None
    rating_count: int = 0
    color: Optional[str] = None
    material: Optional[str] = None
    size_options: List[str] = Field(default_factory=list)
    verified_attributes: Dict[str, Any] = Field(default_factory=dict)
    image_url: Optional[str] = None
    dataset_source: str
    is_synthetic: bool
    matched_fields: List[str] = Field(default_factory=list)


class EvidencePolicyItem(BaseModel):
    section_id: str
    policy_name: str
    title: str
    excerpt: str
    source_file: str
    is_demonstration: bool


class VerificationAudit(BaseModel):
    passed: bool
    checks_run: List[str] = Field(default_factory=list)
    rejected_claims: List[str] = Field(default_factory=list)
    corrections_applied: List[str] = Field(default_factory=list)
    fact_sources: List[str] = Field(default_factory=list)


class TelemetryMetrics(BaseModel):
    latency_ms: float
    retrieval_ms: float
    generation_ms: float
    verification_ms: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Optional[float] = None
    model_name: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[str] = None
    reset_constraints: bool = False
    remove_constraint_key: Optional[str] = None
    adapter_override: Optional[str] = None


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    response_type: Literal["verified_answer", "clarification", "refusal"]
    answer_text: str
    active_constraints: ConstraintState
    products: List[EvidenceProductItem] = Field(default_factory=list)
    policies: List[EvidencePolicyItem] = Field(default_factory=list)
    clarification_options: List[str] = Field(default_factory=list)
    verification: VerificationAudit
    telemetry: TelemetryMetrics
    dataset_notice: str
