"""Persistent multi-turn conversation state, context resolution, and constraint inheritance."""

from app.conversation.clarification_manager import ClarificationManager
from app.conversation.constraint_updates import ConstraintUpdateEngine, MergedConstraintOutcome
from app.conversation.context_resolver import ContextResolver
from app.conversation.contracts import (
    BudgetSnapshot,
    ClarificationOption,
    ConstraintOp,
    ConstraintOperationRecord,
    ConversationState,
    ConversationTurnMessage,
    PendingClarification,
    ResolvedContextSummary,
    TopicTransitionType,
)
from app.conversation.state_manager import ConversationStateManager, PreparedTurnContext
from app.conversation.state_repository import (
    ConversationPermissionError,
    ConversationStateRepository,
    DuplicateTurnError,
    hash_session_token,
)
from app.conversation.topic_switch_detector import TopicSwitchDetector

__all__ = [
    "BudgetSnapshot",
    "ClarificationManager",
    "ClarificationOption",
    "ConstraintOp",
    "ConstraintOperationRecord",
    "ConstraintUpdateEngine",
    "ContextResolver",
    "ConversationPermissionError",
    "ConversationState",
    "ConversationStateManager",
    "ConversationStateRepository",
    "ConversationTurnMessage",
    "DuplicateTurnError",
    "MergedConstraintOutcome",
    "PendingClarification",
    "PreparedTurnContext",
    "ResolvedContextSummary",
    "TopicSwitchDetector",
    "TopicTransitionType",
    "hash_session_token",
]
