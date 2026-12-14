"""Parameterized SQLite persistence for isolated multi-turn ConversationState and turn logs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.conversation.contracts import ConversationState, ConversationTurnMessage
from app.core.exceptions import RealityCheckError, ResourceNotFoundError

_CONVERSATION_DDL = """
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    owner_token_sha256 TEXT,
    current_turn INTEGER NOT NULL DEFAULT 0,
    state_json TEXT NOT NULL,
    dataset_checksum TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversation_turns (
    conversation_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    question_id TEXT,
    message_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    PRIMARY KEY (conversation_id, turn),
    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_conversation_turns_cid
    ON conversation_turns(conversation_id, turn ASC);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_session_token(raw_token: str | None) -> str | None:
    """Hash session ownership token with SHA-256 so raw secrets are never stored in SQLite."""
    if raw_token is None or not raw_token.strip():
        return None
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


class ConversationPermissionError(RealityCheckError):
    """Raised when a caller attempts to access a conversation owned by a different session token."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(
            message,
            code="CONVERSATION_ACCESS_DENIED",
            http_status=403,
            details=details,
        )


class DuplicateTurnError(RealityCheckError):
    """Raised when a duplicate or out-of-sequence turn number is submitted improperly."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(
            message,
            code="INVALID_TURN_SEQUENCE",
            http_status=409,
            details=details,
        )


class ConversationStateRepository:
    """Thread-safe SQLite repository storing isolated conversation states and turn messages."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._lock = threading.RLock()
        self._initialize_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _initialize_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(_CONVERSATION_DDL)
                conn.commit()
            finally:
                conn.close()

    def _verify_owner(self, stored_hash: str | None, caller_token: str | None, conversation_id: str) -> None:
        if stored_hash is None:
            return
        caller_hash = hash_session_token(caller_token)
        if caller_hash != stored_hash:
            raise ConversationPermissionError(
                f"Access denied for conversation {conversation_id!r}: invalid or missing session ownership token.",
                details={"conversation_id": conversation_id},
            )

    def create_conversation(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
        dataset_checksum: str | None = None,
    ) -> ConversationState:
        now = _utc_now_iso()
        token_hash = hash_session_token(session_token)
        state = ConversationState(
            conversation_id=conversation_id,
            current_turn=0,
            dataset_checksum=dataset_checksum,
            created_at_utc=now,
            updated_at_utc=now,
        )
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT owner_token_sha256, state_json FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
                if existing is not None:
                    self._verify_owner(existing["owner_token_sha256"], session_token, conversation_id)
                    return ConversationState.model_validate_json(existing["state_json"])
                conn.execute(
                    """
                    INSERT INTO conversations (
                        conversation_id, owner_token_sha256, current_turn, state_json,
                        dataset_checksum, created_at_utc, updated_at_utc
                    ) VALUES (?, ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        conversation_id,
                        token_hash,
                        state.model_dump_json(),
                        dataset_checksum,
                        now,
                        now,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return state

    def get_state(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
        require_exists: bool = False,
    ) -> ConversationState | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT owner_token_sha256, state_json FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
            finally:
                conn.close()

        if row is None:
            if require_exists:
                raise ResourceNotFoundError(
                    f"Conversation {conversation_id!r} not found.",
                    details={"conversation_id": conversation_id},
                )
            return None

        self._verify_owner(row["owner_token_sha256"], session_token, conversation_id)
        return ConversationState.model_validate_json(row["state_json"])

    def get_turn_message(
        self,
        conversation_id: str,
        turn: int,
        *,
        session_token: str | None = None,
    ) -> ConversationTurnMessage | None:
        with self._lock:
            conn = self._connect()
            try:
                owner_row = conn.execute(
                    "SELECT owner_token_sha256 FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
                if owner_row is None:
                    return None
                self._verify_owner(owner_row["owner_token_sha256"], session_token, conversation_id)
                msg_row = conn.execute(
                    "SELECT message_json FROM conversation_turns WHERE conversation_id = ? AND turn = ?",
                    (conversation_id, turn),
                ).fetchone()
            finally:
                conn.close()
        if msg_row is None:
            return None
        return ConversationTurnMessage.model_validate_json(msg_row["message_json"])

    def list_messages(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> list[ConversationTurnMessage]:
        with self._lock:
            conn = self._connect()
            try:
                owner_row = conn.execute(
                    "SELECT owner_token_sha256 FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
                if owner_row is None:
                    raise ResourceNotFoundError(
                        f"Conversation {conversation_id!r} not found.",
                        details={"conversation_id": conversation_id},
                    )
                self._verify_owner(owner_row["owner_token_sha256"], session_token, conversation_id)
                rows = conn.execute(
                    "SELECT message_json FROM conversation_turns WHERE conversation_id = ? ORDER BY turn ASC",
                    (conversation_id,),
                ).fetchall()
            finally:
                conn.close()
        return [ConversationTurnMessage.model_validate_json(r["message_json"]) for r in rows]

    def save_turn(
        self,
        *,
        state: ConversationState,
        turn_message: ConversationTurnMessage,
        session_token: str | None = None,
    ) -> ConversationState:
        now = _utc_now_iso()
        token_hash = hash_session_token(session_token)
        updated_state = state.model_copy(
            update={
                "current_turn": turn_message.turn,
                "updated_at_utc": now,
                "created_at_utc": state.created_at_utc or now,
            }
        )
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT owner_token_sha256, current_turn FROM conversations WHERE conversation_id = ?",
                    (state.conversation_id,),
                ).fetchone()
                if existing is not None:
                    self._verify_owner(existing["owner_token_sha256"], session_token, state.conversation_id)
                    if turn_message.turn != int(existing["current_turn"]) + 1:
                        raise DuplicateTurnError(
                            f"Turn sequence error in {state.conversation_id!r}: expected turn "
                            f"{int(existing['current_turn']) + 1}, got {turn_message.turn}.",
                            details={
                                "conversation_id": state.conversation_id,
                                "current_turn": int(existing["current_turn"]),
                                "submitted_turn": turn_message.turn,
                            },
                        )
                    conn.execute(
                        """
                        UPDATE conversations
                        SET current_turn = ?, state_json = ?, dataset_checksum = ?, updated_at_utc = ?
                        WHERE conversation_id = ?
                        """,
                        (
                            turn_message.turn,
                            updated_state.model_dump_json(),
                            updated_state.dataset_checksum,
                            now,
                            state.conversation_id,
                        ),
                    )
                else:
                    if turn_message.turn != 1:
                        raise DuplicateTurnError(
                            f"New conversation {state.conversation_id!r} must start at turn 1, got {turn_message.turn}.",
                            details={"conversation_id": state.conversation_id, "submitted_turn": turn_message.turn},
                        )
                    conn.execute(
                        """
                        INSERT INTO conversations (
                            conversation_id, owner_token_sha256, current_turn, state_json,
                            dataset_checksum, created_at_utc, updated_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            state.conversation_id,
                            token_hash,
                            turn_message.turn,
                            updated_state.model_dump_json(),
                            updated_state.dataset_checksum,
                            now,
                            now,
                        ),
                    )

                conn.execute(
                    """
                    INSERT INTO conversation_turns (
                        conversation_id, turn, question_id, message_json, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        state.conversation_id,
                        turn_message.turn,
                        turn_message.question_id,
                        turn_message.model_dump_json(),
                        turn_message.created_at_utc or now,
                    ),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        return updated_state

    def reset_conversation(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
        dataset_checksum: str | None = None,
    ) -> ConversationState:
        """Reset an existing conversation's state and turn log cleanly while preserving ownership."""
        now = _utc_now_iso()
        fresh = ConversationState(
            conversation_id=conversation_id,
            current_turn=0,
            dataset_checksum=dataset_checksum,
            created_at_utc=now,
            updated_at_utc=now,
        )
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT owner_token_sha256 FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
                if existing is not None:
                    self._verify_owner(existing["owner_token_sha256"], session_token, conversation_id)
                    conn.execute("DELETE FROM conversation_turns WHERE conversation_id = ?", (conversation_id,))
                    conn.execute(
                        """
                        UPDATE conversations
                        SET current_turn = 0, state_json = ?, dataset_checksum = ?, updated_at_utc = ?
                        WHERE conversation_id = ?
                        """,
                        (fresh.model_dump_json(), dataset_checksum, now, conversation_id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO conversations (
                            conversation_id, owner_token_sha256, current_turn, state_json,
                            dataset_checksum, created_at_utc, updated_at_utc
                        ) VALUES (?, ?, 0, ?, ?, ?, ?)
                        """,
                        (
                            conversation_id,
                            hash_session_token(session_token),
                            fresh.model_dump_json(),
                            dataset_checksum,
                            now,
                            now,
                        ),
                    )
                conn.commit()
            finally:
                conn.close()
        return fresh

    def delete_conversation(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT owner_token_sha256 FROM conversations WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()
                if existing is None:
                    raise ResourceNotFoundError(
                        f"Conversation {conversation_id!r} not found.",
                        details={"conversation_id": conversation_id},
                    )
                self._verify_owner(existing["owner_token_sha256"], session_token, conversation_id)
                conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
                conn.commit()
            finally:
                conn.close()
        return True

    def clear_all(self) -> None:
        """Clear all stored conversations (used for fresh isolated batch evaluation stores)."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM conversation_turns")
                conn.execute("DELETE FROM conversations")
                conn.commit()
            finally:
                conn.close()

    def count_conversations(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT COUNT(*) AS cnt FROM conversations").fetchone()
                return int(row["cnt"]) if row else 0
            finally:
                conn.close()
