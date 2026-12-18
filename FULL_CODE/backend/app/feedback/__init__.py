"""Persistent customer feedback & missing-product request store."""

from app.feedback.repository import DuplicateFeedbackError, FeedbackRepository
from app.feedback.router import build_feedback_router
from app.feedback.schemas import (
    FeedbackAuditEntry,
    FeedbackCategory,
    FeedbackCreateRequest,
    FeedbackCreateResponse,
    FeedbackListResponse,
    FeedbackRecord,
    FeedbackSentiment,
    FeedbackSessionItem,
    FeedbackStatsSummary,
    FeedbackStatus,
    FeedbackStatusUpdateRequest,
    MissingProductFrequency,
)

__all__ = [
    "DuplicateFeedbackError",
    "FeedbackAuditEntry",
    "FeedbackCategory",
    "FeedbackCreateRequest",
    "FeedbackCreateResponse",
    "FeedbackListResponse",
    "FeedbackRecord",
    "FeedbackRepository",
    "FeedbackSentiment",
    "FeedbackSessionItem",
    "FeedbackStatsSummary",
    "FeedbackStatus",
    "FeedbackStatusUpdateRequest",
    "MissingProductFrequency",
    "build_feedback_router",
]
