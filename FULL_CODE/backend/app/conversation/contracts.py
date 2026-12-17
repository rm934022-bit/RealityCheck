"""Typed Pydantic contracts for persistent multi-turn conversation state and context operations."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.intelligence.contracts import (
    ExclusionConstraint,
    PreviousConversationState,
    SoftPreference,
)
from app.retrieval.contracts import ProductConstraints
from app.schemas.submission import FinalAction, StatedFact, StatedPrice
from app.schemas.verification import VerificationDiagnostics


class ConstraintOp(str, Enum):
    """Structured multi-turn constraint update operations (Section 7)."""

    ADD = "ADD"
    REPLACE = "REPLACE"
    REMOVE = "REMOVE"
    KEEP = "KEEP"
    RESET = "RESET"


class TopicTransitionType(str, Enum):
    """Turn-to-turn dialogue topic transition classification (Section 8)."""

    SAME_TASK_CONTINUATION = "SAME_TASK_CONTINUATION"
    REQUIREMENT_MODIFICATION = "REQUIREMENT_MODIFICATION"
    CANDIDATE_SELECTION = "CANDIDATE_SELECTION"
    NEW_PRODUCT_SEARCH = "NEW_PRODUCT_SEARCH"
    INDEPENDENT_POLICY_QUESTION = "INDEPENDENT_POLICY_QUESTION"
    PRODUCT_DEPENDENT_POLICY_QUESTION = "PRODUCT_DEPENDENT_POLICY_QUESTION"


class ConstraintOperationRecord(BaseModel):
    """Audit record for a single constraint update operation across turns."""

    model_config = ConfigDict(extra="forbid")

    op: ConstraintOp
    field: str
    previous_value: Any = None
    new_value: Any = None
    reason: str = ""


class BudgetSnapshot(BaseModel):
    """Explicit active rupee budget state preserved across turns."""

    model_config = ConfigDict(extra="forbid")

    min_price_inr: int | None = None
    max_price_inr: int | None = None
    min_price_inclusive: bool = True
    max_price_inclusive: bool = True
    exact_price_inr: int | None = None


class ClarificationOption(BaseModel):
    """Selectable product variant option persisted during a pending clarification."""

    model_config = ConfigDict(extra="forbid")

    label: str
    differentiating_field: str
    differentiating_value: Any
    matching_product_ids: list[str] = Field(default_factory=list)
    price_inr: int | None = None
    stock_status: str | None = None


class PendingClarification(BaseModel):
    """Persisted clarification context enabling short follow-up replies without repeating the question."""

    model_config = ConfigDict(extra="forbid")

    original_query: str
    original_facts_requested: list[str] = Field(default_factory=list)
    candidate_product_ids: list[str] = Field(default_factory=list)
    differentiating_fields: list[str] = Field(default_factory=list)
    clarification_question: str
    supported_options: list[ClarificationOption] = Field(default_factory=list)
    active_constraints: ProductConstraints = Field(default_factory=ProductConstraints)
    created_at_turn: int = 1


class ResolvedContextSummary(BaseModel):
    """Outcome of resolving pronouns, ordinals, and relative references against conversation state."""

    model_config = ConfigDict(extra="forbid")

    has_reference: bool = False
    reference_type: str | None = None
    matched_span: str | None = None
    resolved_product_ids: list[str] = Field(default_factory=list)
    is_ambiguous_or_unresolved: bool = False
    ambiguity_reason: str | None = None
    resolved_from_clarification: bool = False


class ConversationTurnMessage(BaseModel):
    """Persisted record of one completed user-assistant turn."""

    model_config = ConfigDict(extra="forbid")

    turn: int = Field(ge=1)
    message_id: str | None = None
    question_id: str | None = None
    response_id: str | None = None
    user_query: str
    action: FinalAction
    answer_text: str
    cited_product_ids: list[str] = Field(default_factory=list)
    recommended_product_ids: list[str] = Field(default_factory=list)
    supporting_product_ids: list[str] = Field(default_factory=list)
    cited_policy_sections: list[str] = Field(default_factory=list)
    stated_prices: list[StatedPrice] = Field(default_factory=list)
    stated_facts: list[StatedFact] = Field(default_factory=list)
    reason_code: str
    topic_transition: TopicTransitionType
    latency_ms: float = Field(ge=0.0)
    tokens_in: int = 0
    tokens_out: int = 0
    verification: VerificationDiagnostics | None = None
    created_at_utc: str


class ConversationState(BaseModel):
    """Authoritative persistent multi-turn conversation state (Section 4)."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    current_turn: int = Field(default=0, ge=0)
    user_queries: list[str] = Field(default_factory=list)
    assistant_responses: list[str] = Field(default_factory=list)
    active_product_ids: list[str] = Field(default_factory=list)
    displayed_product_ids: list[str] = Field(default_factory=list)
    active_brand: str | None = None
    active_product_line: str | None = None
    active_category: str | None = None
    active_sub_category: str | None = None
    active_hard_constraints: ProductConstraints = Field(default_factory=ProductConstraints)
    active_soft_preferences: list[SoftPreference] = Field(default_factory=list)
    active_exclusions: list[ExclusionConstraint] = Field(default_factory=list)
    active_budget: BudgetSnapshot = Field(default_factory=BudgetSnapshot)
    last_requested_facts: list[str] = Field(default_factory=list)
    previous_comparison_targets: list[str] = Field(default_factory=list)
    pending_clarification: PendingClarification | None = None
    previous_action: FinalAction | None = None
    last_resolved_context_reference: ResolvedContextSummary | None = None
    dataset_checksum: str | None = None
    created_at_utc: str = ""
    updated_at_utc: str = ""

    def to_previous_conversation_state(self) -> PreviousConversationState | None:
        """Convert persistent ConversationState into Phase 3 QueryPlanner PreviousConversationState."""
        if self.current_turn == 0:
            return None
        cand_ids = (
            list(self.pending_clarification.candidate_product_ids)
            if self.pending_clarification and self.pending_clarification.candidate_product_ids
            else list(self.displayed_product_ids or self.active_product_ids)
        )
        prior_facts = (
            list(self.pending_clarification.original_facts_requested)
            if self.pending_clarification and self.pending_clarification.original_facts_requested
            else list(self.last_requested_facts)
        )
        return PreviousConversationState(
            prior_query=self.user_queries[-1] if self.user_queries else None,
            active_product_ids=list(self.active_product_ids),
            candidate_product_ids=cand_ids,
            prior_brand=self.active_brand,
            prior_product_line=self.active_product_line,
            prior_category=self.active_category,
            prior_sub_category=self.active_sub_category,
            prior_constraints=self.active_hard_constraints.model_copy(deep=True)
            if self.active_hard_constraints.has_hard_constraints
            else None,
            prior_requested_facts=prior_facts,
            awaiting_clarification=(self.pending_clarification is not None),
        )
