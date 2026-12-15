"""Typed contracts for optional offline local LLM assistance (Phase 5)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LLMModelInfo(BaseModel):
    """Metadata and licence declaration for the optional local instruct LLM."""

    model_config = ConfigDict(extra="forbid")

    model_id: str = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
    revision: str = "91cad51170dc346986eccefdc2dd33a9da36ead9"
    gguf_filename: str = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    licence: str = "Apache-2.0"
    model_path: str
    model_file_present: bool = False
    runtime_backend: str = "unavailable"
    available: bool = False
    enabled_by_default: bool = False


class LLMInterpretationSuggestion(BaseModel):
    """Schema-validated structured query-interpretation suggestion (never supplies facts, prices, or actions)."""

    model_config = ConfigDict(extra="forbid")

    clarified_query: str | None = Field(default=None, max_length=300)
    detected_intent_hint: str | None = Field(default=None, max_length=64)
    intent: str | None = Field(default=None, max_length=64)
    product_entities: list[str] = Field(default_factory=list, max_length=10)
    category: str | None = Field(default=None, max_length=100)
    requested_facts: list[str] = Field(default_factory=list, max_length=10)
    hard_constraints: list[str] = Field(default_factory=list, max_length=10)
    soft_preferences: list[str] = Field(default_factory=list, max_length=10)
    price_boundaries: dict[str, int | float | bool | None] = Field(default_factory=dict)
    attribute_conditions: list[dict[str, str | int | float | bool]] = Field(default_factory=list, max_length=10)
    negation: list[str] = Field(default_factory=list, max_length=10)
    comparison_criteria: list[str] = Field(default_factory=list, max_length=6)
    policy_topics: list[str] = Field(default_factory=list, max_length=6)
    follow_up_references: list[str] = Field(default_factory=list, max_length=6)
    ambiguity: bool = False
    unsupported_instructions: bool = False
    notes: str = Field(default="", max_length=200)


class LLMWordingResult(BaseModel):
    """Outcome of optional non-factual wording polish before FactGate verification."""

    model_config = ConfigDict(extra="forbid")

    rewritten_text: str
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    used_llm: bool = False
    rejected_reason: str | None = None


class LLMStatusResponse(BaseModel):
    """Diagnostic status for GET /api/v1/llm/status."""

    model_config = ConfigDict(extra="forbid")

    enabled_by_default: bool = False
    active: bool = False
    model_info: LLMModelInfo
    notes: str = ""
