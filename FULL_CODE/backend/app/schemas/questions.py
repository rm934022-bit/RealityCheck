"""Official shopper question and multi-turn conversation schemas (isolated from dev truth)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class QuestionRecord(BaseModel):
    """Single shopper query turn from questions_dev.csv or questions_test.csv."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    conversation_id: str
    turn: int
    question_text: str

    @field_validator("question_id", "conversation_id")
    @classmethod
    def _validate_id(cls, value: Any, info) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{info.field_name} must be a non-empty string.")
        if value != value.strip():
            raise ValueError(f"{info.field_name} {value!r} must not have surrounding whitespace.")
        return value

    @field_validator("turn", mode="before")
    @classmethod
    def _validate_positive_turn(cls, value: Any) -> int:
        if isinstance(value, bool):
            raise ValueError("turn must be a positive integer, not boolean.")
        if isinstance(value, int):
            parsed = value
        elif isinstance(value, str) and value.strip().isdigit():
            parsed = int(value.strip())
        else:
            raise ValueError(f"turn must be a positive integer, got {value!r}.")
        if parsed < 1:
            raise ValueError(f"turn must be >= 1, got {parsed}.")
        return parsed

    @field_validator("question_text")
    @classmethod
    def _validate_non_empty_text(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("question_text must be a non-empty string.")
        return value


class ConversationThread(BaseModel):
    """Chronologically ordered turns belonging to a single conversation_id."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turns: list[QuestionRecord]

    @model_validator(mode="after")
    def _check_chronological_turns(self) -> ConversationThread:
        if not self.turns:
            raise ValueError(f"Conversation {self.conversation_id} must contain at least one turn.")
        expected = list(range(1, len(self.turns) + 1))
        actual = [t.turn for t in self.turns]
        if actual != expected:
            raise ValueError(
                f"Conversation {self.conversation_id} has invalid turn sequence {actual}; expected {expected}."
            )
        for t in self.turns:
            if t.conversation_id != self.conversation_id:
                raise ValueError(
                    f"Question {t.question_id} belongs to {t.conversation_id}, not {self.conversation_id}."
                )
        return self
