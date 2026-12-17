"""ConversationStateManager orchestrating isolated persistence, context resolution, and turn updates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.conversation.clarification_manager import ClarificationManager
from app.conversation.constraint_updates import ConstraintUpdateEngine, MergedConstraintOutcome
from app.conversation.context_resolver import ContextResolver
from app.conversation.contracts import (
    BudgetSnapshot,
    ConversationState,
    ConversationTurnMessage,
    PendingClarification,
    ResolvedContextSummary,
    TopicTransitionType,
)
from app.conversation.state_repository import ConversationStateRepository
from app.conversation.topic_switch_detector import TopicSwitchDetector
from app.intelligence.contracts import QueryPlan, RequestedFact
from app.intelligence.conversational_intent import PURE_CONVERSATIONAL_INTENTS
from app.repositories.product_repository import ProductRepository
from app.retrieval.contracts import ProductConstraints
from app.schemas.api import ProductOut
from app.schemas.submission import SubmissionRecord
from app.schemas.verification import VerificationDiagnostics


@dataclass
class PreparedTurnContext:
    """Resolved dialogue context and merged query plan ready for Phase 2 retrieval."""

    prior_state: ConversationState
    effective_turn: int
    transition: TopicTransitionType
    resolved_context: ResolvedContextSummary
    constraint_outcome: MergedConstraintOutcome
    effective_plan: QueryPlan


class ConversationStateManager:
    """Persistent multi-turn dialogue state manager ensuring strict conversation isolation."""

    def __init__(
        self,
        *,
        conversations_db_path: Path,
        product_repo: ProductRepository,
        dataset_checksum: str | None = None,
    ) -> None:
        self._repo = ConversationStateRepository(conversations_db_path)
        self._product_repo = product_repo
        self._dataset_checksum = dataset_checksum
        self._topic_detector = TopicSwitchDetector()
        self._clarification_mgr = ClarificationManager()
        self._context_resolver = ContextResolver(product_repo, self._clarification_mgr)
        self._constraint_engine = ConstraintUpdateEngine(product_repo)

    @property
    def repository(self) -> ConversationStateRepository:
        return self._repo

    @property
    def clarification_manager(self) -> ClarificationManager:
        return self._clarification_mgr

    def create_session(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> ConversationState:
        return self._repo.create_conversation(
            conversation_id,
            session_token=session_token,
            dataset_checksum=self._dataset_checksum,
        )

    def get_session(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
        require_exists: bool = False,
    ) -> ConversationState | None:
        return self._repo.get_state(
            conversation_id,
            session_token=session_token,
            require_exists=require_exists,
        )

    def get_or_init_state(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> ConversationState:
        existing = self._repo.get_state(conversation_id, session_token=session_token, require_exists=False)
        if existing is not None:
            return existing
        return ConversationState(
            conversation_id=conversation_id,
            current_turn=0,
            dataset_checksum=self._dataset_checksum,
        )

    def prepare_turn(
        self,
        *,
        prior_state: ConversationState,
        turn: int | None,
        raw_plan: QueryPlan,
        isolated_turn_plan: QueryPlan,
    ) -> PreparedTurnContext:
        """Resolve context references, topic transitions, and constraint updates before retrieval."""
        effective_turn = turn if turn is not None else (prior_state.current_turn + 1)
        transition = self._topic_detector.detect(plan=raw_plan, prior_state=prior_state)
        resolved_ctx = self._context_resolver.resolve(
            plan=raw_plan,
            prior_state=prior_state,
            transition=transition,
        )

        # Use isolated_turn_plan.hard_constraints (parsed WITHOUT prior_state) as the clean delta from this turn
        constraint_outcome = self._constraint_engine.apply(
            plan=raw_plan,
            prior_state=prior_state,
            transition=transition,
            resolved_context=resolved_ctx,
            raw_turn_constraints=isolated_turn_plan.hard_constraints,
        )

        # Build effective requested facts:
        # When starting a new search, never leak prior turn requested facts; when resolving a pending clarification, restore them!
        if transition == TopicTransitionType.NEW_PRODUCT_SEARCH:
            effective_facts = list(isolated_turn_plan.requested_facts)
        else:
            effective_facts = list(raw_plan.requested_facts)
        if resolved_ctx.resolved_from_clarification and prior_state.pending_clarification is not None:
            explicit_now = [
                rf for rf in effective_facts if rf.source_span != "implicit_product_lookup"
            ]
            if not explicit_now:
                effective_facts = [
                    RequestedFact(
                        field=fld,
                        policy_exception_section=("3.1" if fld == "warranty_months" else None),
                        source_span="restored_from_pending_clarification",
                    )
                    for fld in prior_state.pending_clarification.original_facts_requested
                ]

        # If a pending clarification reply narrowed to >= 2 variants (e.g. 'blue' matched 2 sizes), constrain retrieval
        effective_hc = constraint_outcome.hard_constraints
        if (
            resolved_ctx.resolved_from_clarification
            and len(resolved_ctx.resolved_product_ids) >= 2
            and prior_state.pending_clarification is not None
        ):
            # Merge pending active_constraints with current turn's attribute constraints
            base_pc = prior_state.pending_clarification.active_constraints.model_copy(deep=True)
            for ac in isolated_turn_plan.hard_constraints.attribute_constraints:
                base_pc.attribute_constraints = [x for x in base_pc.attribute_constraints if x.key != ac.key] + [ac]
            if isolated_turn_plan.hard_constraints.brand:
                base_pc.brand = isolated_turn_plan.hard_constraints.brand
            if isolated_turn_plan.hard_constraints.product_line:
                base_pc.product_line = isolated_turn_plan.hard_constraints.product_line
            effective_hc = base_pc

        effective_plan = raw_plan.model_copy(
            update={
                "hard_constraints": effective_hc,
                "exclusions": constraint_outcome.exclusions,
                "soft_preferences": constraint_outcome.soft_preferences,
                "requested_facts": effective_facts,
            }
        )

        return PreparedTurnContext(
            prior_state=prior_state,
            effective_turn=effective_turn,
            transition=transition,
            resolved_context=resolved_ctx,
            constraint_outcome=constraint_outcome,
            effective_plan=effective_plan,
        )

    def commit_turn(
        self,
        *,
        prepared: PreparedTurnContext,
        record: SubmissionRecord,
        reason_code: str,
        selected_products: list[ProductOut],
        displayed_product_ids: list[str],
        pending_clarification: PendingClarification | None,
        comparison_target_ids: list[str],
        verification: VerificationDiagnostics | None = None,
        session_token: str | None = None,
        message_id: str | None = None,
        response_id: str | None = None,
        recommended_product_ids: list[str] | None = None,
        supporting_product_ids: list[str] | None = None,
    ) -> ConversationState:
        """Persist updated ConversationState and turn log atomically."""
        prior = prepared.prior_state
        plan = prepared.effective_plan
        transition = prepared.transition
        now = datetime.now(timezone.utc).isoformat()

        new_queries = [*prior.user_queries, plan.original_query]
        new_responses = [*prior.assistant_responses, record.answer_text]

        # Independent policy questions & pure non-reset unknown/conversational turns preserve active shopping constraints and displayed products!
        is_pure_conversational_preserve = (
            plan.conversational_intent in PURE_CONVERSATIONAL_INTENTS
            and prior.current_turn > 0
            and not record.cited_product_ids
            and not record.cited_policy_sections
        )
        is_non_reset_paused_unknown = (
            reason_code == "INSUFFICIENT_QUERY_EVIDENCE"
            and transition != TopicTransitionType.NEW_PRODUCT_SEARCH
            and not record.cited_product_ids
            and not record.cited_policy_sections
            and prior.current_turn > 0
        )
        if (
            transition == TopicTransitionType.INDEPENDENT_POLICY_QUESTION
            or is_non_reset_paused_unknown
            or is_pure_conversational_preserve
        ):
            next_state = prior.model_copy(
                update={
                    "current_turn": prepared.effective_turn,
                    "user_queries": new_queries,
                    "assistant_responses": new_responses,
                    "previous_action": record.action,
                    "dataset_checksum": self._dataset_checksum,
                    "updated_at_utc": now,
                }
            )
        else:
            hc = plan.hard_constraints
            lead_prod = selected_products[0] if len(selected_products) == 1 else None
            active_ids = (
                [lead_prod.product_id]
                if lead_prod is not None and record.action.value == "answer"
                else (list(record.cited_product_ids[:1]) if len(record.cited_product_ids) == 1 else [])
            )
            disp_ids = list(dict.fromkeys(displayed_product_ids or record.cited_product_ids))

            active_brand = hc.brand or (lead_prod.brand if lead_prod else None)
            if active_brand is None and selected_products:
                brands_set = {p.brand for p in selected_products}
                if len(brands_set) == 1:
                    active_brand = next(iter(brands_set))

            active_line = hc.product_line or (lead_prod.product_line if lead_prod else None)
            active_cat = hc.category or (
                selected_products[0].category
                if selected_products and len({p.category for p in selected_products}) == 1
                else (plan.category_gate.matched_categories[0] if len(plan.category_gate.matched_categories) == 1 else prior.active_category)
            )
            active_sub = hc.sub_category or (
                selected_products[0].sub_category
                if selected_products and len({p.sub_category for p in selected_products}) == 1
                else (plan.category_gate.matched_sub_categories[0] if len(plan.category_gate.matched_sub_categories) == 1 else None)
            )

            explicit_fact_names = [
                rf.field for rf in plan.requested_facts if rf.source_span != "implicit_product_lookup"
            ] or [rf.field for rf in plan.requested_facts]

            next_state = ConversationState(
                conversation_id=prior.conversation_id,
                current_turn=prepared.effective_turn,
                user_queries=new_queries,
                assistant_responses=new_responses,
                active_product_ids=active_ids,
                displayed_product_ids=disp_ids,
                active_brand=active_brand,
                active_product_line=active_line,
                active_category=active_cat,
                active_sub_category=active_sub,
                active_hard_constraints=hc.model_copy(deep=True),
                active_soft_preferences=list(plan.soft_preferences),
                active_exclusions=list(plan.exclusions),
                active_budget=BudgetSnapshot(
                    min_price_inr=hc.min_price_inr,
                    max_price_inr=hc.max_price_inr,
                    min_price_inclusive=hc.min_price_inclusive,
                    max_price_inclusive=hc.max_price_inclusive,
                    exact_price_inr=hc.exact_price_inr,
                ),
                last_requested_facts=explicit_fact_names,
                previous_comparison_targets=list(comparison_target_ids),
                pending_clarification=pending_clarification,
                previous_action=record.action,
                last_resolved_context_reference=prepared.resolved_context
                if prepared.resolved_context.has_reference
                else prior.last_resolved_context_reference,
                dataset_checksum=self._dataset_checksum,
                created_at_utc=prior.created_at_utc or now,
                updated_at_utc=now,
            )

        turn_msg = ConversationTurnMessage(
            turn=prepared.effective_turn,
            message_id=message_id,
            question_id=record.question_id,
            response_id=response_id,
            user_query=plan.original_query,
            action=record.action,
            answer_text=record.answer_text,
            cited_product_ids=list(record.cited_product_ids),
            recommended_product_ids=list(recommended_product_ids or []),
            supporting_product_ids=list(supporting_product_ids or []),
            cited_policy_sections=list(record.cited_policy_sections),
            stated_prices=list(record.stated_prices),
            stated_facts=list(record.stated_facts),
            reason_code=reason_code,
            topic_transition=transition,
            latency_ms=record.latency_ms,
            tokens_in=record.tokens_in,
            tokens_out=record.tokens_out,
            verification=verification,
            created_at_utc=now,
        )
        return self._repo.save_turn(
            state=next_state,
            turn_message=turn_msg,
            session_token=session_token,
        )
