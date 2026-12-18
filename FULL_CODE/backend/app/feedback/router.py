"""Public customer feedback endpoints (conversation-scoped, never auto-mutating catalogue)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request

from app.conversation.state_repository import ConversationStateRepository
from app.core.config import Settings
from app.core.exceptions import InvalidFilterError
from app.feedback.repository import FeedbackRepository
from app.feedback.schemas import (
    FeedbackCreateRequest,
    FeedbackCreateResponse,
    FeedbackSessionListResponse,
)


def get_feedback_repository(request: Request) -> FeedbackRepository:
    return request.app.state.feedback_repo


def _verify_conversation_session(
    *,
    settings: Settings,
    conversation_id: str,
    session_token: str | None,
    catalogue_mode: str | None,
) -> None:
    """Verify conversation_id & X-Session-Token when session exists in official or sandbox conversation store."""
    mode = (catalogue_mode or "official").strip().lower()
    conv_db = (
        settings.sandbox_conversations_db_path
        if mode == "sandbox"
        else settings.conversations_db_path
    )
    if not conv_db.is_file():
        return
    repo = ConversationStateRepository(conv_db)
    # If the conversation exists in SQLite, enforce X-Session-Token match to protect conversation privacy
    try:
        state = repo.get_state(conversation_id, session_token=session_token)
        if state is None and not session_token:
            # New or unpersisted synthetic conversation_id is still bounded to exact message_id
            return
    except Exception:
        # Fallback check on the other conversation DB in case caller toggled mode
        other_db = (
            settings.conversations_db_path
            if mode == "sandbox"
            else settings.sandbox_conversations_db_path
        )
        if other_db.is_file():
            other_repo = ConversationStateRepository(other_db)
            other_state = other_repo.get_state(conversation_id, session_token=session_token)
            if other_state is not None:
                return
        raise


def build_feedback_router() -> APIRouter:
    router = APIRouter(prefix="/feedback", tags=["Customer Feedback"])

    @router.post("", response_model=FeedbackCreateResponse, status_code=201)
    def submit_customer_feedback(
        payload: FeedbackCreateRequest,
        request: Request,
        repo: Annotated[FeedbackRepository, Depends(get_feedback_repository)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
        x_catalogue_mode: Annotated[str | None, Header(alias="X-Catalogue-Mode", max_length=24)] = None,
    ) -> FeedbackCreateResponse:
        cfg: Settings = request.app.state.settings
        _verify_conversation_session(
            settings=cfg,
            conversation_id=payload.conversation_id,
            session_token=x_session_token,
            catalogue_mode=x_catalogue_mode,
        )
        rec = repo.create_feedback(payload)
        return FeedbackCreateResponse(persisted=True, feedback=rec)

    @router.get("/session", response_model=FeedbackSessionListResponse)
    def list_conversation_feedback(
        request: Request,
        repo: Annotated[FeedbackRepository, Depends(get_feedback_repository)],
        conversation_id: Annotated[str, Query(min_length=1, max_length=128)],
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token", max_length=256)] = None,
        x_catalogue_mode: Annotated[str | None, Header(alias="X-Catalogue-Mode", max_length=24)] = None,
    ) -> FeedbackSessionListResponse:
        cfg: Settings = request.app.state.settings
        mode = (x_catalogue_mode or "official").strip().lower()
        conv_db = (
            cfg.sandbox_conversations_db_path
            if mode == "sandbox"
            else cfg.conversations_db_path
        )
        # Conversation privacy: only return feedback for an active caller conversation with valid token
        if conv_db.is_file():
            conv_repo = ConversationStateRepository(conv_db)
            state = conv_repo.get_state(conversation_id, session_token=x_session_token)
            if state is None and not x_session_token:
                raise InvalidFilterError("Valid X-Session-Token is required to inspect conversation feedback.")
        items = repo.list_for_conversation(conversation_id)
        return FeedbackSessionListResponse(conversation_id=conversation_id, items=items)

    return router
