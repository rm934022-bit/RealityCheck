"""Evidence-driven deterministic decision engine package."""

from app.decision.contracts import (
    DecisionResult,
    EvidenceSufficiencyResult,
    PerFactVariantStatus,
    SupportedFactItem,
    VariantAgreementReport,
)
from app.decision.decision_engine import DecisionEngine
from app.decision.evidence_sufficiency import EvidenceSufficiencyAnalyzer
from app.decision.policy_decision import PolicyDecisionHelper
from app.decision.reason_codes import DecisionReasonCode
from app.decision.variant_fact_agreement import (
    VariantFactAgreementEngine,
    extract_authoritative_field,
)

__all__ = [
    "DecisionEngine",
    "DecisionReasonCode",
    "DecisionResult",
    "EvidenceSufficiencyAnalyzer",
    "EvidenceSufficiencyResult",
    "PerFactVariantStatus",
    "PolicyDecisionHelper",
    "SupportedFactItem",
    "VariantAgreementReport",
    "VariantFactAgreementEngine",
    "extract_authoritative_field",
]
