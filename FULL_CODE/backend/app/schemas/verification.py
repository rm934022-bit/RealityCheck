"""Leaf schema definitions for RealityCheck FactGate verification diagnostics."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class VerificationStatus(str, Enum):
    """Internal verification statuses emitted by RealityCheck FactGate."""

    VERIFIED = "VERIFIED"
    REPAIRED = "REPAIRED"
    UNSUPPORTED = "UNSUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    INVALID_CITATION = "INVALID_CITATION"
    CONSTRAINT_VIOLATION = "CONSTRAINT_VIOLATION"
    BLOCKED = "BLOCKED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ClaimVerificationResult(BaseModel):
    """Verification outcome for an individual factual claim, citation, or constraint."""

    model_config = ConfigDict(extra="forbid")

    claim_type: str
    product_id: str | None = None
    field: str | None = None
    status: VerificationStatus
    repaired: bool = False
    blocked: bool = False
    detail: str = ""


class VerificationDiagnostics(BaseModel):
    """Separate Phase 5 FactGate diagnostics (never serialized into official submission JSONL)."""

    model_config = ConfigDict(extra="forbid")

    claims_checked: int = 0
    claims_verified: int = 0
    claims_repaired: int = 0
    claims_blocked: int = 0
    invalid_citations_detected: int = 0
    constraint_violations_detected: int = 0
    verification_latency_ms: float = 0.0
    release_status: VerificationStatus = VerificationStatus.VERIFIED
    facts_verified: bool = True
    relevance_verified: bool = True
    policy_verified: bool = True
    comparison_verified: bool = True
    verification_scope: str = "full"
    passed_without_modification: bool = True
    degraded_action: bool = False
    adjustments: list[str] = Field(default_factory=list)
    claim_results: list[ClaimVerificationResult] = Field(default_factory=list)
    factgate_version: str = "realitycheck-2.3-factgate-v2"
    response_id: str | None = None
