"""Typed Pydantic contracts for EvidenceSufficiency, VariantAgreement, and DecisionResult."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.conversation.contracts import ClarificationOption
from app.decision.reason_codes import DecisionReasonCode
from app.retrieval.contracts import ProductConstraints
from app.schemas.api import ProductOut
from app.schemas.policy import PolicySection
from app.schemas.submission import FinalAction


class PerFactVariantStatus(BaseModel):
    """Variant dispersion status for one requested product field across all relevant variants."""

    model_config = ConfigDict(extra="forbid")

    field: str
    status: Literal[
        "single_variant",
        "all_agree",
        "disagree_values",
        "incomplete_some_missing",
        "all_missing",
        "warranty_absent_policy_3_1",
    ]
    distinct_values: list[Any] = Field(default_factory=list)
    present_count: int = 0
    missing_count: int = 0


class VariantAgreementReport(BaseModel):
    """Complete variant fact agreement evaluation over all relevant matching products."""

    model_config = ConfigDict(extra="forbid")

    relevant_variant_count: int = 0
    relevant_product_ids: list[str] = Field(default_factory=list)
    identical_title_collision: bool = False
    differentiating_fields: list[str] = Field(default_factory=list)
    fact_statuses: list[PerFactVariantStatus] = Field(default_factory=list)
    all_requested_facts_agree: bool = True
    any_requested_fact_disagrees: bool = False
    any_requested_fact_all_missing: bool = False
    requires_policy_3_1_warranty_citation: bool = False


class EvidenceSufficiencyResult(BaseModel):
    """Structured evidence evaluation computed prior to final action selection (Section 10)."""

    model_config = ConfigDict(extra="forbid")

    retrieval_available: bool = True
    adversarial_override_detected: bool = False
    adversarial_reason: str | None = None
    non_existent_sku_requested: str | None = None
    has_blocking_unsupported_signal: bool = False
    blocking_unsupported_code: str | None = None
    has_contradictory_constraints: bool = False
    contradiction_messages: list[str] = Field(default_factory=list)
    context_unresolved: bool = False
    context_ambiguity_reason: str | None = None
    is_browse_or_recommendation: bool = False
    is_comparison: bool = False
    is_superlative: bool = False
    is_policy_request: bool = False
    product_exists: bool = False
    identity_sufficiently_resolved: bool = False
    mandatory_constraints_satisfied: bool = True
    requested_facts_supported: bool = True
    missing_fact_fields: list[str] = Field(default_factory=list)
    policy_evidence_exists: bool = False
    policy_conditions_sufficient: bool = True
    missing_policy_condition_prompt: str | None = None
    variants_agree: bool = True
    customer_can_resolve_uncertainty: bool = False


class SupportedFactItem(BaseModel):
    """Authoritative product fact verified for inclusion in response text and stated_facts."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    field: str
    value: Any
    expected_value_check: Any = None
    is_verification_question: bool = False


class DecisionResult(BaseModel):
    """Deterministic, explainable decision output driving Grounded ResponseBuilder (Section 12)."""

    model_config = ConfigDict(extra="forbid")

    action: FinalAction
    reason_code: DecisionReasonCode
    selected_products: list[ProductOut] = Field(default_factory=list)
    selected_product_ids: list[str] = Field(default_factory=list)
    selected_policies: list[PolicySection] = Field(default_factory=list)
    selected_policy_sections: list[str] = Field(default_factory=list)
    facts_requested: list[str] = Field(default_factory=list)
    supported_facts: list[SupportedFactItem] = Field(default_factory=list)
    missing_facts: list[str] = Field(default_factory=list)
    clarification_options: list[ClarificationOption] = Field(default_factory=list)
    clarification_prompt_hint: str | None = None
    refusal_explanation_hint: str | None = None
    applicable_constraints: ProductConstraints = Field(default_factory=ProductConstraints)
    comparison_pairs: list[ProductOut] = Field(default_factory=list)
    superlative_tie_ids: list[str] = Field(default_factory=list)
    requires_warranty_policy_3_1_explanation: bool = False
    rule_trace: list[str] = Field(default_factory=list)
