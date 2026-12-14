"""PreliminaryFactSafetyGate validating every response before release (Section 26)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import ProductRepository
from app.response.response_builder import ComposedDraftResponse
from app.response.submission_serializer import SubmissionSerializer
from app.schemas.submission import FinalAction, SubmissionRecord
from app.verification.citation_validator import CitationValidator
from app.verification.fact_validator import FactValidator
from app.verification.price_validator import PriceValidator


class SafetyGateReport(BaseModel):
    """Audit report emitted by PreliminaryFactSafetyGate for each released prediction."""

    model_config = ConfigDict(extra="forbid")

    passed_without_modification: bool = True
    adjustments: list[str] = Field(default_factory=list)
    degraded_action: bool = False


class PreliminaryFactSafetyGate:
    """Lightweight deterministic release verifier guaranteeing zero hallucinated prices or invalid citations."""

    def __init__(
        self,
        *,
        product_repo: ProductRepository,
        policy_repo: PolicyRepository,
        valid_product_ids: set[str],
    ) -> None:
        self._product_repo = product_repo
        all_sections = policy_repo.list_sections()
        valid_psections = {s.section_id for s in all_sections}
        policy_amounts = {
            float(amt)
            for s in all_sections
            for amt in s.mentioned_rupee_amounts
        }
        self._citation_validator = CitationValidator(
            valid_product_ids=valid_product_ids,
            valid_policy_sections=valid_psections,
        )
        self._fact_validator = FactValidator()
        self._price_validator = PriceValidator(policy_rupee_amounts=policy_amounts)

    def verify_and_serialize(
        self,
        *,
        question_id: str,
        draft: ComposedDraftResponse,
        conversation_queries: list[str],
        latency_ms: float,
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> tuple[SubmissionRecord, SafetyGateReport]:
        adjustments: list[str] = []
        degraded = False
        action = draft.action
        answer_text = (draft.answer_text or "").strip()

        if not answer_text:
            answer_text = "Sorry, I cannot verify an answer for that request from our catalogue."
            action = FinalAction.REFUSE
            degraded = True
            adjustments.append("Empty answer_text degraded safely to FinalAction.REFUSE.")

        # 1. Validate & deduplicate citations
        clean_pids, clean_secs, cit_adj = self._citation_validator.validate_and_repair(
            action=action,
            cited_product_ids=draft.cited_product_ids,
            cited_policy_sections=draft.cited_policy_sections,
        )
        adjustments.extend(cit_adj)

        # Hydrate authoritative cited ProductOut records directly from read-only SQLite
        hydrated_list = self._product_repo.get_many_by_ids(clean_pids)
        cited_by_id = {p.product_id: p for p in hydrated_list}

        # 2. Validate stated_facts against authoritative cited products
        if action == FinalAction.REFUSE:
            clean_facts = []
            clean_prices = []
            # Also check free-text rupee tokens on refusal text so no stray currency amount is ungrounded
            safe_text, _, pr_adj = self._price_validator.validate_and_repair(
                answer_text=answer_text,
                cited_products_by_id={},
                cited_product_ids=[],
                cited_policy_sections=[],
                stated_prices=[],
                conversation_queries=conversation_queries,
            )
            answer_text = safe_text
            adjustments.extend(pr_adj)
        else:
            clean_facts, fact_adj = self._fact_validator.validate_and_repair(
                cited_products_by_id=cited_by_id,
                cited_product_ids=clean_pids,
                stated_facts=draft.stated_facts,
            )
            adjustments.extend(fact_adj)

            safe_text, clean_prices, pr_adj = self._price_validator.validate_and_repair(
                answer_text=answer_text,
                cited_products_by_id=cited_by_id,
                cited_product_ids=clean_pids,
                cited_policy_sections=clean_secs,
                stated_prices=draft.stated_prices,
                conversation_queries=conversation_queries,
            )
            answer_text = safe_text
            adjustments.extend(pr_adj)

        record = SubmissionSerializer.serialize(
            question_id=question_id,
            action=action,
            answer_text=answer_text,
            cited_product_ids=clean_pids,
            cited_policy_sections=clean_secs,
            stated_prices=clean_prices,
            stated_facts=clean_facts,
            latency_ms=latency_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
        report = SafetyGateReport(
            passed_without_modification=(len(adjustments) == 0),
            adjustments=adjustments,
            degraded_action=degraded,
        )
        return record, report
