"""Typed Pydantic contracts for RealityCheck 2.0 Phase 2 Hybrid Retrieval Engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.api import ProductOut
from app.schemas.catalogue import StockStatus
from app.schemas.policy import PolicySection

AttributeOpLiteral = Literal["eq", "gt", "gte", "lt", "lte", "contains", "exists", "missing"]
RetrievalModeLiteral = Literal[
    "hybrid",
    "hybrid_constrained",
    "exact_only",
    "lexical_fts5",
    "fuzzy_rapidfuzz",
    "char_ngram",
    "semantic_faiss",
]
SuperlativeKindLiteral = Literal[
    "cheapest",
    "most_expensive",
    "highest_rated",
    "highest_discount",
    "largest_attribute",
    "smallest_attribute",
]
EntityTypeLiteral = Literal[
    "product_id",
    "brand",
    "product_line",
    "category",
    "sub_category",
    "colour",
    "material",
    "attribute_key",
]
CategoryGateStatusLiteral = Literal[
    "recognized_category",
    "recognized_entity_only",
    "ambiguous_type",
    "unsupported_type",
    "insufficient_evidence",
]


class AttributeConstraint(BaseModel):
    """Typed constraint over one of the 158 structured product attribute keys."""

    model_config = ConfigDict(extra="forbid")

    key: str
    op: AttributeOpLiteral = "eq"
    value: Any = None
    alternative_keys: list[str] = Field(default_factory=list)
    source_span: str | None = None

    @field_validator("key")
    @classmethod
    def _non_empty_key(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("AttributeConstraint.key must be non-empty.")
        return cleaned


class ProductConstraints(BaseModel):
    """Structured mandatory filters applied prior to candidate ranking."""

    model_config = ConfigDict(extra="forbid")

    exact_product_id: str | None = None
    exact_title: str | None = None
    category: str | None = None
    sub_category: str | None = None
    sub_categories: list[str] = Field(default_factory=list)
    brand: str | None = None
    product_line: str | None = None

    min_price_inr: int | None = Field(default=None, ge=0)
    max_price_inr: int | None = Field(default=None, ge=0)
    min_price_inclusive: bool = True
    max_price_inclusive: bool = True
    exact_price_inr: int | None = Field(default=None, ge=0)

    orderable_only: bool = False
    stock_statuses: list[StockStatus] = Field(default_factory=list)

    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    max_rating: float | None = Field(default=None, ge=0.0, le=5.0)

    attribute_constraints: list[AttributeConstraint] = Field(default_factory=list)

    @property
    def has_hard_constraints(self) -> bool:
        return any(
            [
                self.exact_product_id is not None,
                self.exact_title is not None,
                self.category is not None,
                self.sub_category is not None,
                bool(self.sub_categories),
                self.brand is not None,
                self.product_line is not None,
                self.min_price_inr is not None,
                self.max_price_inr is not None,
                self.exact_price_inr is not None,
                self.orderable_only,
                bool(self.stock_statuses),
                self.min_rating is not None,
                self.max_rating is not None,
                bool(self.attribute_constraints),
            ]
        )


class SuperlativeSpec(BaseModel):
    """Deterministic superlative operation over the complete eligible product set."""

    model_config = ConfigDict(extra="forbid")

    kind: SuperlativeKindLiteral
    attribute_key: str | None = None


class RetrievalQuery(BaseModel):
    """Input request contract for hybrid product retrieval."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(max_length=1000)
    limit: int = Field(default=10, ge=1, le=50)
    mode: RetrievalModeLiteral = "hybrid_constrained"
    auto_extract_constraints: bool = True
    constraints: ProductConstraints | None = None
    superlative: SuperlativeSpec | None = None
    detect_comparisons: bool = True
    include_all_eligible_ids: bool = True


class ResolvedEntity(BaseModel):
    """Catalogue entity resolved from shopper text (similarity_score is an uncalibrated [0..100] score)."""

    model_config = ConfigDict(extra="forbid")

    entity_type: EntityTypeLiteral
    canonical_value: str
    parent_brand: str | None = None
    parent_category: str | None = None
    candidate_values: list[str] = Field(default_factory=list)
    match_method: str
    similarity_score: float = Field(ge=0.0, le=100.0)
    is_ambiguous: bool = False
    matched_span: str


class CategoryGateSignal(BaseModel):
    """Taxonomy & head-noun gate signal emitted for downstream decision making (no final refusal here)."""

    model_config = ConfigDict(extra="forbid")

    status: CategoryGateStatusLiteral
    matched_categories: list[str] = Field(default_factory=list)
    matched_sub_categories: list[str] = Field(default_factory=list)
    matched_head_nouns: list[str] = Field(default_factory=list)
    unsupported_terms: list[str] = Field(default_factory=list)
    confidence_note: str = ""


class ConstraintValidationResult(BaseModel):
    """Explicit post-hydration mandatory constraint check result."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    checked_constraints: list[str] = Field(default_factory=list)
    failed_constraints: list[str] = Field(default_factory=list)


class CandidateSignalBreakdown(BaseModel):
    """Internal per-channel rank and raw score diagnostics (not verified product facts)."""

    model_config = ConfigDict(extra="forbid")

    exact_id_rank: int | None = None
    exact_title_rank: int | None = None
    entity_rank: int | None = None
    fts5_rank: int | None = None
    fts5_bm25: float | None = None
    fuzzy_rank: int | None = None
    fuzzy_score: float | None = None
    ngram_rank: int | None = None
    ngram_score: float | None = None
    semantic_rank: int | None = None
    semantic_cosine: float | None = None
    rrf_score: float = 0.0


class AmbiguitySummary(BaseModel):
    """Variant dispersion summary across the full eligible/matching product set."""

    model_config = ConfigDict(extra="forbid")

    has_multiple_variants: bool = False
    variant_count: int = 0
    distinct_prices: list[int] = Field(default_factory=list)
    distinct_stock_statuses: list[str] = Field(default_factory=list)
    differing_attribute_keys: list[str] = Field(default_factory=list)
    identical_title_collision: bool = False


class ProductCandidate(BaseModel):
    """Ranked authoritative product candidate with provenance and constraint verification."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    product: ProductOut
    rank: int
    match_methods: list[str]
    matching_fields: list[str]
    constraint_validation: ConstraintValidationResult
    diagnostics: CandidateSignalBreakdown


class ComparisonSideResult(BaseModel):
    """Independent candidate set and ambiguity status for one target of a comparison query."""

    model_config = ConfigDict(extra="forbid")

    target_label: str
    effective_constraints: ProductConstraints
    eligible_count: int
    eligible_product_ids: list[str] = Field(default_factory=list)
    candidates: list[ProductCandidate] = Field(default_factory=list)
    ambiguity: AmbiguitySummary


class RetrievalDiagnostics(BaseModel):
    """Measured stage-by-stage wall-clock durations and subsystem availability."""

    model_config = ConfigDict(extra="forbid")

    normalization_ms: float = 0.0
    entity_resolution_ms: float = 0.0
    constraint_filtering_ms: float = 0.0
    lexical_ms: float = 0.0
    fuzzy_ms: float = 0.0
    ngram_ms: float = 0.0
    query_embedding_ms: float = 0.0
    semantic_ms: float = 0.0
    fusion_ms: float = 0.0
    total_latency_ms: float = 0.0
    fts5_available: bool = False
    semantic_available: bool = False
    embedding_model_id: str | None = None
    warnings: list[str] = Field(default_factory=list)


class RetrievalResult(BaseModel):
    """Complete product retrieval output contract."""

    model_config = ConfigDict(extra="forbid")

    original_query: str
    normalized_query: str
    decomposed_query: str
    tokens: list[str]
    resolved_entities: list[ResolvedEntity]
    applied_constraints: ProductConstraints
    applied_superlative: SuperlativeSpec | None = None
    requested_attribute_keys: list[str] = Field(default_factory=list)
    eligible_candidate_count: int
    eligible_product_ids: list[str] = Field(default_factory=list)
    ranked_candidates: list[ProductCandidate]
    superlative_tie_product_ids: list[str] = Field(default_factory=list)
    comparison_targets: list[ComparisonSideResult] = Field(default_factory=list)
    ambiguity: AmbiguitySummary
    category_gate: CategoryGateSignal
    retrieval_mode: str
    latency_ms: float
    diagnostics: RetrievalDiagnostics


class PolicyRetrievalQuery(BaseModel):
    """Input request contract for store policy subsection retrieval."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(max_length=1000)
    limit: int = Field(default=5, ge=1, le=30)
    product_category_hint: str | None = Field(default=None, max_length=120)
    include_parent_sections: bool = False
    mode: RetrievalModeLiteral = "hybrid"


class PolicyCandidate(BaseModel):
    """Ranked authoritative policy subsection candidate with cross-references."""

    model_config = ConfigDict(extra="forbid")

    section_id: str
    section: PolicySection
    rank: int
    match_methods: list[str]
    matched_topics: list[str] = Field(default_factory=list)
    resolved_cross_references: list[PolicySection] = Field(default_factory=list)
    diagnostics: CandidateSignalBreakdown


class PolicyRetrievalResult(BaseModel):
    """Complete policy retrieval output contract."""

    model_config = ConfigDict(extra="forbid")

    original_query: str
    normalized_query: str
    detected_topics: list[str]
    product_category_context: str | None = None
    policy_gap_signals: list[str] = Field(default_factory=list)
    candidates: list[PolicyCandidate]
    retrieval_mode: str
    latency_ms: float
    diagnostics: RetrievalDiagnostics


class RetrievalStatusResponse(BaseModel):
    """Status payload for GET /api/v1/retrieval/status."""

    model_config = ConfigDict(extra="forbid")

    ready: bool
    active_retrieval_mode: str
    product_count: int
    policy_subsection_count: int
    lexicon_ready: bool
    lexicon_stats: dict[str, int]
    fts5_available: bool
    product_fts5_indexed: int
    policy_fts5_indexed: int
    semantic_available: bool
    embedding_model: dict[str, Any] | None = None
    product_faiss_manifest: dict[str, Any] | None = None
    policy_faiss_manifest: dict[str, Any] | None = None
