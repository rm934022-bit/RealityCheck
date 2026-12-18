"""Strict Pydantic v2 schemas for customer feedback and missing-product requests."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FeedbackSentiment = Literal["positive", "negative"]
FeedbackCategory = Literal[
    "missing_product",
    "incorrect_info",
    "irrelevant_recommendation",
    "incorrect_price",
    "incorrect_policy",
    "other",
]
FeedbackStatus = Literal["Pending", "Under Review", "Resolved", "Rejected"]


def _clean_text(v: str | None, *, max_len: int) -> str | None:
    if v is None:
        return None
    cleaned = " ".join(v.strip().split())
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        return cleaned[:max_len]
    return cleaned


class FeedbackCreateRequest(BaseModel):
    """Customer-submitted feedback payload bound to a specific assistant message."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=128)
    message_id: str = Field(min_length=1, max_length=128)
    question_id: str | None = Field(default=None, max_length=128)
    user_query: str = Field(min_length=1, max_length=1000)
    assistant_action: Literal["answer", "clarify", "refuse"]
    assistant_answer_excerpt: str = Field(default="", max_length=1000)
    reason_code: str | None = Field(default=None, max_length=80)
    cited_product_ids: list[str] = Field(default_factory=list, max_length=20)
    cited_policy_sections: list[str] = Field(default_factory=list, max_length=20)
    sentiment: FeedbackSentiment
    category: FeedbackCategory = "other"
    requested_product_term: str | None = Field(default=None, max_length=120)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("conversation_id", "message_id", "user_query")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Field must be non-empty.")
        return cleaned

    @field_validator("question_id", "reason_code", "requested_product_term", "comment")
    @classmethod
    def _clean_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        return cleaned or None

    @field_validator("cited_product_ids", "cited_policy_sections")
    @classmethod
    def _dedup_citations(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for item in v:
            s = item.strip()
            if s and len(s) <= 64 and s not in out:
                out.append(s)
        return out

    @model_validator(mode="after")
    def _validate_category_rules(self) -> FeedbackCreateRequest:
        self.assistant_answer_excerpt = (_clean_text(self.assistant_answer_excerpt, max_len=1000) or "")
        if self.category == "missing_product" and not self.requested_product_term:
            self.requested_product_term = _clean_text(self.user_query, max_len=120)
        return self


class FeedbackRecord(BaseModel):
    """Persisted feedback record returned by customer and admin endpoints."""

    model_config = ConfigDict(extra="forbid")

    feedback_id: str
    conversation_id: str
    message_id: str
    question_id: str | None = None
    user_query: str
    assistant_action: Literal["answer", "clarify", "refuse"]
    assistant_answer_excerpt: str = ""
    reason_code: str | None = None
    cited_product_ids: list[str] = Field(default_factory=list)
    cited_policy_sections: list[str] = Field(default_factory=list)
    sentiment: FeedbackSentiment
    category: FeedbackCategory
    requested_product_term: str | None = None
    comment: str | None = None
    status: FeedbackStatus
    admin_notes: str | None = None
    reviewed_by: str | None = None
    created_at_utc: str
    updated_at_utc: str


class FeedbackCreateResponse(BaseModel):
    """Confirmation payload returned only after durable SQLite commit."""

    model_config = ConfigDict(extra="forbid")

    persisted: bool = True
    feedback: FeedbackRecord


class FeedbackSessionItem(BaseModel):
    """Privacy-safe minimal feedback status returned for the caller's active conversation."""

    model_config = ConfigDict(extra="forbid")

    feedback_id: str
    message_id: str
    sentiment: FeedbackSentiment
    category: FeedbackCategory
    status: FeedbackStatus
    requested_product_term: str | None = None
    created_at_utc: str


class FeedbackSessionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    items: list[FeedbackSessionItem] = Field(default_factory=list)


class MissingProductFrequency(BaseModel):
    """Aggregated demand count for an unavailable product term requested by shoppers."""

    model_config = ConfigDict(extra="forbid")

    requested_term: str
    request_count: int
    pending_count: int
    latest_requested_at_utc: str


class FeedbackStatsSummary(BaseModel):
    """Dynamic SQLite-computed customer feedback metrics (never fabricated)."""

    model_config = ConfigDict(extra="forbid")

    total_feedback: int
    positive_count: int
    negative_count: int
    missing_product_count: int
    incorrect_answer_count: int
    pending_count: int
    under_review_count: int
    resolved_count: int
    rejected_count: int
    top_missing_products: list[MissingProductFrequency] = Field(default_factory=list)


class FeedbackListResponse(BaseModel):
    """Paginated admin feedback listing."""

    model_config = ConfigDict(extra="forbid")

    items: list[FeedbackRecord]
    total: int
    limit: int
    offset: int
    has_more: bool


class FeedbackStatusUpdateRequest(BaseModel):
    """Admin status workflow and notes mutation payload."""

    model_config = ConfigDict(extra="forbid")

    status: FeedbackStatus
    admin_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("admin_notes")
    @classmethod
    def _clean_notes(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned[:2000] if cleaned else None


class FeedbackAuditEntry(BaseModel):
    """Admin status-change audit record for feedback review actions."""

    model_config = ConfigDict(extra="forbid")

    audit_id: int
    feedback_id: str
    previous_status: FeedbackStatus
    new_status: FeedbackStatus
    admin_notes: str | None = None
    admin_username: str
    timestamp_utc: str
