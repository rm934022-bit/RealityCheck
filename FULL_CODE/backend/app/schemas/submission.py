"""Official R3 submission and prediction response contract schemas (aligned with evaluate.py)."""

from __future__ import annotations

import json
import math
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import MAX_EVALUATOR_COUNT


class FinalAction(str, Enum):
    """The only three permitted final actions in R3."""

    ANSWER = "answer"
    CLARIFY = "clarify"
    REFUSE = "refuse"


def _is_valid_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value)) and abs(float(value)) < 1e15
    except OverflowError:
        return False


def _validate_fact_scalar_or_list(value: Any) -> Any:
    """Preserve exact bool, int, float, str, list, or None without coercing types; forbid dicts."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) >= 10**15:
            raise ValueError("Numeric stated_facts value exceeds evaluator bound.")
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or abs(value) >= 1e15:
            raise ValueError(f"stated_facts float value must be finite, got {value!r}.")
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        raise ValueError("stated_facts.value must not be a JSON object/dict per evaluate.py.")
    if isinstance(value, list):
        validated_items = []
        for elem in value:
            if isinstance(elem, (dict, list)):
                raise ValueError("stated_facts list elements must be scalar values (bool, int, float, str, None).")
            validated_items.append(_validate_fact_scalar_or_list(elem))
        return validated_items
    raise ValueError(f"Unsupported stated_facts value type: {type(value).__name__}.")


class StatedPrice(BaseModel):
    """Structured selling price assertion in stated_prices."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    price_inr: int | float

    @field_validator("product_id")
    @classmethod
    def _check_product_id(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("stated_prices.product_id must be a non-empty string.")
        return value

    @field_validator("price_inr", mode="before")
    @classmethod
    def _check_price(cls, value: Any) -> int | float:
        if not _is_valid_finite_number(value):
            raise ValueError(f"stated_prices.price_inr must be a finite number, got {value!r}.")
        if value < 0:
            raise ValueError(f"stated_prices.price_inr must be >= 0, got {value!r}.")
        # Preserve exact int when an integer rupee amount is supplied
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        return float(value)


class StatedFact(BaseModel):
    """Structured non-price (or discount/MRP) fact assertion in stated_facts."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    field: str
    value: Any

    @field_validator("product_id", "field")
    @classmethod
    def _check_non_empty_str(cls, value: Any, info) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"stated_facts.{info.field_name} must be a non-empty string.")
        return value

    @field_validator("value", mode="before")
    @classmethod
    def _check_exact_fact_value(cls, value: Any) -> Any:
        return _validate_fact_scalar_or_list(value)


class SubmissionRecord(BaseModel):
    """Single JSONL prediction line conforming strictly to evaluate.py validate_submission()."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    action: FinalAction
    answer_text: str
    cited_product_ids: list[str] = Field(default_factory=list)
    cited_policy_sections: list[str] = Field(default_factory=list)
    stated_prices: list[StatedPrice] = Field(default_factory=list)
    stated_facts: list[StatedFact] = Field(default_factory=list)
    latency_ms: float
    tokens_in: int
    tokens_out: int

    @field_validator("question_id")
    @classmethod
    def _check_question_id(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("question_id must be a non-empty string.")
        if value != value.strip():
            raise ValueError(f"question_id {value!r} must not have leading or trailing whitespace.")
        return value

    @field_validator("answer_text", mode="before")
    @classmethod
    def _check_answer_text(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("answer_text must be a string.")
        return value

    @field_validator("cited_product_ids", "cited_policy_sections", mode="before")
    @classmethod
    def _check_str_list(cls, value: Any, info) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
            raise ValueError(f"{info.field_name} must be a list of non-empty strings.")
        return value

    @field_validator("latency_ms", mode="before")
    @classmethod
    def _check_latency(cls, value: Any) -> float:
        if not _is_valid_finite_number(value):
            raise ValueError(f"latency_ms must be a finite non-negative number, got {value!r}.")
        val = float(value)
        if not (0.0 <= val <= MAX_EVALUATOR_COUNT):
            raise ValueError(f"latency_ms must be between 0 and {MAX_EVALUATOR_COUNT}, got {val}.")
        return val

    @field_validator("tokens_in", "tokens_out", mode="before")
    @classmethod
    def _check_tokens(cls, value: Any, info) -> int:
        if not _is_valid_finite_number(value) or not float(value).is_integer():
            raise ValueError(f"{info.field_name} must be a whole number >= 0, got {value!r}.")
        val = int(value)
        if not (0 <= val <= MAX_EVALUATOR_COUNT):
            raise ValueError(f"{info.field_name} must be between 0 and {MAX_EVALUATOR_COUNT}, got {val}.")
        return val

    def to_jsonl_line(self) -> str:
        """Serialize record to an official UTF-8 JSONL line."""
        payload = self.model_dump(mode="json")
        # Ensure UTF-8 encodability
        encoded = json.dumps(payload, ensure_ascii=False)
        encoded.encode("utf-8")
        return encoded


class SubmissionBatch(BaseModel):
    """Collection of submission records enforcing unique question_ids."""

    model_config = ConfigDict(extra="forbid")

    records: list[SubmissionRecord]

    @model_validator(mode="after")
    def _enforce_unique_question_ids(self) -> SubmissionBatch:
        seen: dict[str, int] = {}
        for idx, rec in enumerate(self.records, start=1):
            if rec.question_id in seen:
                raise ValueError(
                    f"Duplicate question_id {rec.question_id!r} at index {idx} (first seen at {seen[rec.question_id]})."
                )
            seen[rec.question_id] = idx
        return self

    def to_jsonl(self) -> str:
        """Render complete JSONL content with trailing newline."""
        if not self.records:
            return ""
        return "\n".join(rec.to_jsonl_line() for rec in self.records) + "\n"

    @classmethod
    def from_jsonl_text(cls, text: str) -> SubmissionBatch:
        """Parse and validate a JSONL string into a SubmissionBatch."""
        records: list[SubmissionRecord] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise ValueError(f"Line {idx} must be a JSON object.")
            records.append(SubmissionRecord.model_validate(raw))
        return cls(records=records)
