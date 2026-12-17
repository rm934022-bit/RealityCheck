"""Typed Pydantic contracts for RealityCheck 2.0 Phase 3 Query Intelligence & QueryPlan."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.retrieval.contracts import (
    CategoryGateSignal,
    PolicyRetrievalResult,
    ProductConstraints,
    ResolvedEntity,
    RetrievalModeLiteral,
    RetrievalResult,
    SuperlativeSpec,
)


class QueryLanguage(str, Enum):
    """Detected query language and script profile."""

    ENGLISH = "english"
    HINGLISH = "hinglish"
    HINDI_DEVANAGARI = "hindi_devanagari"
    MIXED_SCRIPT = "mixed_script"
    UNKNOWN = "unknown"


class QueryIntent(str, Enum):
    """Internal query-intelligence intent classes (official final actions remain answer/clarify/refuse)."""

    PRODUCT_LOOKUP = "PRODUCT_LOOKUP"
    PRODUCT_SEARCH = "PRODUCT_SEARCH"
    PRICE_LOOKUP = "PRICE_LOOKUP"
    MRP_LOOKUP = "MRP_LOOKUP"
    DISCOUNT_LOOKUP = "DISCOUNT_LOOKUP"
    STOCK_LOOKUP = "STOCK_LOOKUP"
    ATTRIBUTE_LOOKUP = "ATTRIBUTE_LOOKUP"
    PRODUCT_COMPARISON = "PRODUCT_COMPARISON"
    PRODUCT_SUPERLATIVE = "PRODUCT_SUPERLATIVE"
    PRODUCT_RECOMMENDATION = "PRODUCT_RECOMMENDATION"
    POLICY_QUERY = "POLICY_QUERY"
    PRODUCT_POLICY_QUERY = "PRODUCT_POLICY_QUERY"
    FOLLOW_UP = "FOLLOW_UP"
    CLARIFICATION_RESPONSE = "CLARIFICATION_RESPONSE"
    UNSUPPORTED_REQUEST = "UNSUPPORTED_REQUEST"
    UNKNOWN = "UNKNOWN"


class ConversationalIntent(str, Enum):
    """Dedicated conversational intent taxonomy separating social/meta turns from shopping queries."""

    GREETING = "GREETING"
    FAREWELL = "FAREWELL"
    GRATITUDE = "GRATITUDE"
    ACKNOWLEDGEMENT = "ACKNOWLEDGEMENT"
    SMALL_TALK = "SMALL_TALK"
    ASSISTANT_IDENTITY = "ASSISTANT_IDENTITY"
    CAPABILITY_QUERY = "CAPABILITY_QUERY"
    HELP_REQUEST = "HELP_REQUEST"
    APOLOGY = "APOLOGY"
    USER_FEEDBACK = "USER_FEEDBACK"
    GENERAL_OUT_OF_SCOPE = "GENERAL_OUT_OF_SCOPE"
    SHOPPING_QUERY = "SHOPPING_QUERY"
    CONTEXTUAL_FOLLOW_UP = "CONTEXTUAL_FOLLOW_UP"


class RequirementStrength(str, Enum):
    """Requirement classification distinguishing hard filters from soft preferences and exclusions."""

    MANDATORY = "mandatory"
    PREFERRED = "preferred"
    EXCLUDED = "excluded"
    ALTERNATIVE = "alternative"
    UNRESOLVED = "unresolved"


class NumericRole(str, Enum):
    """Semantic role of a parsed numeric expression in a shopper query."""

    PRICE_BUDGET = "price_budget"
    EXACT_PRICE = "exact_price"
    MODEL_IDENTIFIER = "model_identifier"
    PRODUCT_SERIES = "product_series"
    CAPACITY_VOLUME = "capacity_volume"
    POWER_WATTAGE = "power_wattage"
    BATTERY_CAPACITY = "battery_capacity"
    BATTERY_DURATION = "battery_duration"
    WEIGHT = "weight"
    DIMENSION = "dimension"
    PACK_QUANTITY = "pack_quantity"
    PIECE_COUNT = "piece_count"
    WARRANTY_DURATION = "warranty_duration"
    RATING_THRESHOLD = "rating_threshold"
    SPF_RATING = "spf_rating"
    AGE_GROUP = "age_group"
    SPEED_OR_SETTING = "speed_or_setting"
    UNCLASSIFIED_NUMBER = "unclassified_number"


class RequestedFact(BaseModel):
    """Explicit factual field requested by the shopper (distinct from a filtering constraint)."""

    model_config = ConfigDict(extra="forbid")

    field: str
    alternative_fields: list[str] = Field(default_factory=list)
    expected_value_check: Any = None
    is_verification_question: bool = False
    policy_exception_section: str | None = None
    source_span: str = ""


class ParsedNumericExpression(BaseModel):
    """Structured numeric token/phrase with role, unit, and dimensionally valid conversions."""

    model_config = ConfigDict(extra="forbid")

    raw_span: str
    value: int | float
    upper_value: int | float | None = None
    raw_unit: str | None = None
    canonical_unit: str | None = None
    converted_value: int | float | None = None
    converted_unit: str | None = None
    role: NumericRole
    mapped_field: str | None = None
    operator: Literal["lt", "lte", "gt", "gte", "eq", "between"] | None = None
    boundary_uncertain: bool = False


class SoftPreference(BaseModel):
    """Non-mandatory preference or subjective quality (never converted into invented product facts)."""

    model_config = ConfigDict(extra="forbid")

    dimension: str
    preferred_value: Any = None
    strength: RequirementStrength = RequirementStrength.PREFERRED
    is_verifiable_field: bool = False
    source_span: str


class ExclusionConstraint(BaseModel):
    """Explicit negated requirement or excluded entity/attribute value."""

    model_config = ConfigDict(extra="forbid")

    field: str
    excluded_value: Any
    strength: RequirementStrength = RequirementStrength.EXCLUDED
    scope_uncertain: bool = False
    source_span: str


class AlternativeConstraintGroup(BaseModel):
    """Disjunctive acceptable values for a single filter field (e.g. 'black or blue backpack')."""

    model_config = ConfigDict(extra="forbid")

    field: str
    acceptable_values: list[Any]
    strength: RequirementStrength = RequirementStrength.ALTERNATIVE
    source_span: str


class ComparisonTargetPlan(BaseModel):
    """Independent target specification for one branch of a product comparison."""

    model_config = ConfigDict(extra="forbid")

    label: str
    resolved_entities: list[ResolvedEntity] = Field(default_factory=list)
    constraints: ProductConstraints
    source_span: str


class ComparisonSpec(BaseModel):
    """Structured comparison plan separating targets and explicit comparison criteria."""

    model_config = ConfigDict(extra="forbid")

    comparison_type: Literal[
        "colour",
        "model_or_line",
        "brand",
        "variant_size_or_pack",
        "context_follow_up",
        "general",
    ]
    criterion_fields: list[str] = Field(default_factory=list)
    criterion_missing: bool = False
    targets: list[ComparisonTargetPlan] = Field(default_factory=list)


class PolicyTopicMatch(BaseModel):
    """Matched official policy topic with category conditions and candidate subsections."""

    model_config = ConfigDict(extra="forbid")

    topic_id: str
    section_ids: list[str]
    topic_title: str
    product_dependent: bool = False
    applicable_categories: list[str] = Field(default_factory=list)
    applicable_sub_categories: list[str] = Field(default_factory=list)
    condition_notes: str = ""
    matched_span: str = ""


class WarrantyPolicyInterpretation(BaseModel):
    """Explicit Policy Section 3.1 warranty interpretation metadata."""

    model_config = ConfigDict(extra="forbid")

    warranty_queried: bool = False
    query_aspect: Literal[
        "duration_or_eligibility",
        "claim_procedure",
        "coverage_scope",
        "exclusions",
        "none",
    ] = "none"
    missing_attribute_policy_section: str | None = None
    notes: str = ""


class PreviousConversationState(BaseModel):
    """Optional prior-turn state supplied to the parser for context-reference resolution."""

    model_config = ConfigDict(extra="forbid")

    prior_query: str | None = None
    active_product_ids: list[str] = Field(default_factory=list)
    candidate_product_ids: list[str] = Field(default_factory=list)
    prior_brand: str | None = None
    prior_product_line: str | None = None
    prior_category: str | None = None
    prior_sub_category: str | None = None
    prior_constraints: ProductConstraints | None = None
    prior_requested_facts: list[str] = Field(default_factory=list)
    awaiting_clarification: bool = False


class ContextReference(BaseModel):
    """Detected anaphoric or relative reference to earlier conversation turns."""

    model_config = ConfigDict(extra="forbid")

    reference_type: Literal[
        "pronoun_singular",
        "pronoun_dual_or_plural",
        "ordinal_selection",
        "relative_price_shift",
        "same_brand_or_type",
        "constraint_replacement",
        "budget_adjustment",
        "variant_refinement",
    ]
    matched_span: str
    ordinal_index: int | None = None
    resolved_product_ids: list[str] = Field(default_factory=list)
    is_unresolved: bool = False


class ConstraintUpdateSummary(BaseModel):
    """Tracks inherited, added, replaced, and removed constraints relative to prior state."""

    model_config = ConfigDict(extra="forbid")

    inherited_fields: list[str] = Field(default_factory=list)
    added_fields: list[str] = Field(default_factory=list)
    replaced_fields: list[str] = Field(default_factory=list)
    removed_fields: list[str] = Field(default_factory=list)


class AmbiguitySignal(BaseModel):
    """Machine-readable ambiguity classification distinguishing identity vs factual ambiguity."""

    model_config = ConfigDict(extra="forbid")

    code: str
    ambiguity_class: Literal[
        "identity",
        "factual",
        "criterion",
        "constraint",
        "context",
        "policy",
        "linguistic",
    ]
    description: str
    affected_fields: list[str] = Field(default_factory=list)


class UnsupportedRequestSignal(BaseModel):
    """Structured out-of-scope or unsupported request indicator for Phase 4 action selection."""

    model_config = ConfigDict(extra="forbid")

    reason_code: Literal[
        "UNSUPPORTED_PRODUCT_CATEGORY",
        "EXTERNAL_RETAILER_PRODUCT",
        "EXTERNAL_PRICE_COMPARISON",
        "ACCOUNT_OR_ORDER_SPECIFIC",
        "ORDER_TRACKING_EXECUTION",
        "PAYMENT_OR_CHECKOUT_EXECUTION",
        "UNSUPPORTED_POLICY_TOPIC",
        "UNSUPPORTED_SPECIFICATION",
        "FABRICATION_REQUEST",
    ]
    matched_terms: list[str] = Field(default_factory=list)
    policy_redirect_section: str | None = None
    description: str


class PlanValidationReport(BaseModel):
    """Validation result produced by QueryPlanValidator."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)


class QueryPlan(BaseModel):
    """Complete, validated structured query plan driving Phase 2 retrieval engines."""

    model_config = ConfigDict(extra="forbid")

    original_query: str
    normalized_query: str
    decomposed_query: str
    detected_language: QueryLanguage
    language_markers: list[str] = Field(default_factory=list)

    primary_intent: QueryIntent
    secondary_intents: list[QueryIntent] = Field(default_factory=list)
    conversational_intent: ConversationalIntent = ConversationalIntent.SHOPPING_QUERY
    leading_social_intent: ConversationalIntent | None = None
    leading_social_span: str | None = None

    resolved_entities: list[ResolvedEntity] = Field(default_factory=list)
    unresolved_entities: list[str] = Field(default_factory=list)
    category_gate: CategoryGateSignal

    requested_facts: list[RequestedFact] = Field(default_factory=list)
    numeric_expressions: list[ParsedNumericExpression] = Field(default_factory=list)

    hard_constraints: ProductConstraints = Field(default_factory=ProductConstraints)
    soft_preferences: list[SoftPreference] = Field(default_factory=list)
    exclusions: list[ExclusionConstraint] = Field(default_factory=list)
    alternative_constraint_groups: list[AlternativeConstraintGroup] = Field(default_factory=list)

    comparison: ComparisonSpec | None = None
    superlative: SuperlativeSpec | None = None

    policy_topics: list[PolicyTopicMatch] = Field(default_factory=list)
    warranty_interpretation: WarrantyPolicyInterpretation = Field(
        default_factory=WarrantyPolicyInterpretation
    )

    context_references: list[ContextReference] = Field(default_factory=list)
    constraint_updates: ConstraintUpdateSummary = Field(default_factory=ConstraintUpdateSummary)

    ambiguity_signals: list[AmbiguitySignal] = Field(default_factory=list)
    unsupported_signals: list[UnsupportedRequestSignal] = Field(default_factory=list)
    unresolved_spans: list[str] = Field(default_factory=list)

    validation: PlanValidationReport = Field(
        default_factory=lambda: PlanValidationReport(is_valid=True)
    )
    parsing_latency_ms: float = Field(default=0.0, ge=0.0)


class IntelligenceParseRequest(BaseModel):
    """Request payload for POST /api/v1/intelligence/parse and /analyze."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(max_length=1000)
    previous_state: PreviousConversationState | None = None
    limit: int = Field(default=10, ge=1, le=50)
    retrieval_mode: RetrievalModeLiteral = "hybrid_constrained"


class VariantFactAgreement(BaseModel):
    """Evaluates whether retrieved product variants agree or disagree on requested facts."""

    model_config = ConfigDict(extra="forbid")

    field: str
    distinct_values: list[Any] = Field(default_factory=list)
    missing_count: int = 0
    all_variants_agree: bool = True


class IntelligenceAnalyzeResponse(BaseModel):
    """End-to-end diagnostic response executing a validated QueryPlan against Phase 2 retrieval."""

    model_config = ConfigDict(extra="forbid")

    plan: QueryPlan
    product_retrieval: RetrievalResult | None = None
    policy_retrieval: PolicyRetrievalResult | None = None
    variant_fact_agreement: list[VariantFactAgreement] = Field(default_factory=list)
    parsing_latency_ms: float
    retrieval_latency_ms: float
    total_latency_ms: float


class IntelligenceStatusResponse(BaseModel):
    """Status payload for GET /api/v1/intelligence/status."""

    model_config = ConfigDict(extra="forbid")

    ready: bool
    supported_intents: list[str]
    supported_languages: list[str]
    bilingual_expression_groups: int
    bilingual_pattern_count: int
    attribute_registry_count: int
    top_level_fact_fields: list[str]
    policy_topic_count: int
    supported_units: list[str]
    retrieval_ready: bool
