"""Grounded ResponseBuilder orchestrating text composition, citations, and structured facts."""

from __future__ import annotations

from dataclasses import dataclass

from app.decision.contracts import DecisionResult
from app.decision.reason_codes import DecisionReasonCode
from app.intelligence.contracts import QueryPlan
from app.response.citation_builder import CitationBuilder
from app.response.clarification_builder import ClarificationBuilder
from app.response.comparison_answers import ComparisonAnswerComposer
from app.response.conversational_answers import ConversationalAnswerComposer, build_mixed_intent_opener
from app.response.fact_assembler import FactAssembler
from app.response.policy_answers import PolicyAnswerComposer
from app.response.product_answers import ProductAnswerComposer
from app.response.refusal_builder import RefusalBuilder
from app.schemas.submission import FinalAction, StatedFact, StatedPrice


@dataclass
class ComposedDraftResponse:
    """Pre-verification composed response ready for PreliminaryFactSafetyGate."""

    action: FinalAction
    answer_text: str
    cited_product_ids: list[str]
    cited_policy_sections: list[str]
    stated_prices: list[StatedPrice]
    stated_facts: list[StatedFact]


class GroundedResponseBuilder:
    """Deterministic grounded response builder covering all Phase 4 actions and query types."""

    def __init__(self, *, valid_product_ids: set[str], valid_policy_sections: set[str]) -> None:
        self._citation_builder = CitationBuilder(
            valid_product_ids=valid_product_ids,
            valid_policy_sections=valid_policy_sections,
        )
        self._fact_assembler = FactAssembler()
        self._product_composer = ProductAnswerComposer()
        self._comparison_composer = ComparisonAnswerComposer()
        self._policy_composer = PolicyAnswerComposer()
        self._clarification_builder = ClarificationBuilder()
        self._refusal_builder = RefusalBuilder()
        self._conversational_composer = ConversationalAnswerComposer()

    def build(self, *, plan: QueryPlan, decision: DecisionResult, turn: int = 1) -> ComposedDraftResponse:
        conversational_codes = {
            DecisionReasonCode.CONVERSATIONAL_GREETING,
            DecisionReasonCode.CONVERSATIONAL_FAREWELL,
            DecisionReasonCode.CONVERSATIONAL_GRATITUDE,
            DecisionReasonCode.CONVERSATIONAL_ACKNOWLEDGEMENT,
            DecisionReasonCode.CONVERSATIONAL_SMALL_TALK,
            DecisionReasonCode.CONVERSATIONAL_IDENTITY,
            DecisionReasonCode.CONVERSATIONAL_CAPABILITY,
            DecisionReasonCode.CONVERSATIONAL_HELP,
            DecisionReasonCode.CONVERSATIONAL_APOLOGY,
            DecisionReasonCode.CONVERSATIONAL_FEEDBACK,
            DecisionReasonCode.GENERAL_OUT_OF_SCOPE,
        }
        if decision.reason_code in conversational_codes:
            text = self._conversational_composer.compose(plan=plan, decision=decision, turn=turn)
            return ComposedDraftResponse(
                action=decision.action,
                answer_text=text,
                cited_product_ids=[],
                cited_policy_sections=[],
                stated_prices=[],
                stated_facts=[],
            )

        cited_products, cited_policies = self._citation_builder.build_citations(decision)

        if decision.action == FinalAction.REFUSE:
            text = self._refusal_builder.compose(plan=plan, decision=decision)
            return ComposedDraftResponse(
                action=FinalAction.REFUSE,
                answer_text=text,
                cited_product_ids=[],
                cited_policy_sections=[],
                stated_prices=[],
                stated_facts=[],
            )

        opener = build_mixed_intent_opener(plan)

        if decision.action == FinalAction.CLARIFY:
            text = f"{opener}{self._clarification_builder.compose(decision=decision)}"
            # Clarification bullets display authoritative candidate prices -> populate stated_prices for cited SKUs
            prices, _ = self._fact_assembler.assemble(
                decision=decision,
                cited_product_ids=cited_products,
                include_prices_for_cited=bool(cited_products),
            )
            return ComposedDraftResponse(
                action=FinalAction.CLARIFY,
                answer_text=text,
                cited_product_ids=cited_products,
                cited_policy_sections=cited_policies,
                stated_prices=prices,
                stated_facts=[],
            )

        # FinalAction.ANSWER
        if decision.reason_code == DecisionReasonCode.COMPARISON_RESOLVED:
            text = self._comparison_composer.compose(plan=plan, decision=decision)
        elif decision.reason_code in (
            DecisionReasonCode.SUPPORTED_POLICY,
            DecisionReasonCode.PRODUCT_DEPENDENT_POLICY_RESOLVED,
        ):
            text = self._policy_composer.compose(decision=decision)
        else:
            text = self._product_composer.compose(plan=plan, decision=decision)

        text = f"{opener}{text}"
        prices, facts = self._fact_assembler.assemble(
            decision=decision,
            cited_product_ids=cited_products,
            include_prices_for_cited=bool(cited_products),
        )
        return ComposedDraftResponse(
            action=FinalAction.ANSWER,
            answer_text=text,
            cited_product_ids=cited_products,
            cited_policy_sections=cited_policies,
            stated_prices=prices,
            stated_facts=facts,
        )
