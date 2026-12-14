"""Shared ShoppingAssistantService powering both FastAPI chat endpoints and batch prediction CLI."""

from __future__ import annotations

import secrets
import threading
import time
import uuid
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.conversation.clarification_manager import ClarificationManager
from app.conversation.contracts import (
    ConstraintOperationRecord,
    ConversationState,
    ConversationTurnMessage,
    PendingClarification,
    ResolvedContextSummary,
    TopicTransitionType,
)
from app.conversation.state_manager import ConversationStateManager
from app.core.exceptions import DatabaseNotReadyError
from app.decision.contracts import (
    DecisionResult,
    EvidenceSufficiencyResult,
    VariantAgreementReport,
)
from app.decision.decision_engine import DecisionEngine
from app.decision.evidence_sufficiency import EvidenceSufficiencyAnalyzer
from app.decision.reason_codes import DecisionReasonCode
from app.decision.variant_fact_agreement import VariantFactAgreementEngine
from app.intelligence.contracts import QueryIntent, QueryPlan
from app.intelligence.intelligence_service import (
    IntelligenceService,
    get_cached_intelligence_service,
)
from app.repositories.metadata_repository import MetadataRepository
from app.repositories.policy_repository import PolicyRepository
from app.repositories.product_repository import ProductRepository
from app.response.response_builder import GroundedResponseBuilder
from app.retrieval.contracts import (
    AttributeConstraint,
    ComparisonSideResult,
    PolicyRetrievalQuery,
    PolicyRetrievalResult,
    ProductCandidate,
    RetrievalDiagnostics,
    RetrievalModeLiteral,
    RetrievalQuery,
    RetrievalResult,
)
from app.retrieval.diagnostics import compute_ambiguity_summary
from app.schemas.submission import FinalAction, SubmissionRecord
from app.verification.preliminary_gate import PreliminaryFactSafetyGate, SafetyGateReport


class ChatTurnRequest(BaseModel):
    """Validated request body for POST /api/v1/chat."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=128)
    turn: int | None = Field(default=None, ge=1, le=1000)
    question_id: str | None = Field(default=None, min_length=1, max_length=128)
    retrieval_mode: RetrievalModeLiteral = "hybrid_constrained"


class TurnDiagnostics(BaseModel):
    """Internal explainable pipeline diagnostics stored separately from official submission JSONL."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn: int
    topic_transition: TopicTransitionType
    resolved_context: ResolvedContextSummary
    constraint_operations: list[ConstraintOperationRecord] = Field(default_factory=list)
    effective_plan: QueryPlan
    evidence_sufficiency: EvidenceSufficiencyResult
    variant_agreement: VariantAgreementReport
    reason_code: DecisionReasonCode
    rule_trace: list[str] = Field(default_factory=list)
    safety_gate: SafetyGateReport
    parsing_latency_ms: float
    retrieval_latency_ms: float
    decision_and_composition_latency_ms: float
    total_latency_ms: float


class AssistantTurnResult(BaseModel):
    """Combined return value of ShoppingAssistantService containing official payload, state, and diagnostics."""

    model_config = ConfigDict(extra="forbid")

    response: SubmissionRecord
    conversation_id: str
    turn: int
    session_token: str | None = None
    state: ConversationState
    diagnostics: TurnDiagnostics


class ConversationCreateRequest(BaseModel):
    """Optional request payload for POST /api/v1/conversations."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str | None = Field(default=None, min_length=1, max_length=128)


class ConversationCreateResponse(BaseModel):
    """Response payload for POST /api/v1/conversations."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    session_token: str
    state: ConversationState


class ConversationMessagesResponse(BaseModel):
    """Response payload for GET /api/v1/conversations/{conversation_id}/messages."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    total_turns: int
    messages: list[ConversationTurnMessage]


class ConversationDeleteResponse(BaseModel):
    """Response payload for DELETE /api/v1/conversations/{conversation_id}."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    deleted: bool


class DecisionStatusResponse(BaseModel):
    """Response payload for GET /api/v1/decision/status."""

    model_config = ConfigDict(extra="forbid")

    ready: bool
    phase: str
    supported_actions: list[str]
    supported_reason_codes: list[str]
    preliminary_safety_gate_active: bool
    llm_inference_active: bool
    stored_conversations_count: int
    intelligence_ready: bool
    retrieval_ready: bool


class ShoppingAssistantService:
    """Shared deterministic grounded assistant service for interactive chat and batch evaluation."""

    def __init__(
        self,
        *,
        db_path: Path,
        conversations_db_path: Path,
        indexes_dir: Path,
        models_dir: Path,
        embedding_model_name: str = "all-MiniLM-L6-v2",
    ) -> None:
        self._db_path = db_path.resolve()
        self._conv_db_path = conversations_db_path.resolve()
        self._indexes_dir = indexes_dir.resolve()
        self._models_dir = models_dir.resolve()
        self._model_name = embedding_model_name
        self._init_lock = threading.RLock()

        self._initialized = False
        self._product_repo: ProductRepository | None = None
        self._policy_repo: PolicyRepository | None = None
        self._intel_svc: IntelligenceService | None = None
        self._state_mgr: ConversationStateManager | None = None
        self._clarification_mgr = ClarificationManager()
        self._variant_engine: VariantFactAgreementEngine | None = None
        self._sufficiency_analyzer: EvidenceSufficiencyAnalyzer | None = None
        self._decision_engine: DecisionEngine | None = None
        self._response_builder: GroundedResponseBuilder | None = None
        self._safety_gate: PreliminaryFactSafetyGate | None = None

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            if not self._db_path.is_file():
                raise DatabaseNotReadyError(
                    f"SQLite database does not exist at {self._db_path}. Run scripts/prepare_data.py first.",
                    details={"db_path": str(self._db_path)},
                )
            self._product_repo = ProductRepository(self._db_path)
            self._policy_repo = PolicyRepository(self._db_path)
            meta_repo = MetadataRepository(self._db_path)
            readiness = meta_repo.get_readiness()

            self._intel_svc = get_cached_intelligence_service(
                db_path=self._db_path,
                indexes_dir=self._indexes_dir,
                models_dir=self._models_dir,
                embedding_model_name=self._model_name,
            )
            lexicon = self._intel_svc.retrieval_service.product_engine.lexicon
            all_policy_sections = {s.section_id for s in self._policy_repo.list_sections()}

            self._state_mgr = ConversationStateManager(
                conversations_db_path=self._conv_db_path,
                product_repo=self._product_repo,
                dataset_checksum=readiness.catalogue_sha256,
            )
            self._variant_engine = VariantFactAgreementEngine(
                self._product_repo, self._clarification_mgr
            )
            self._sufficiency_analyzer = EvidenceSufficiencyAnalyzer(lexicon)
            self._decision_engine = DecisionEngine(
                product_repo=self._product_repo,
                policy_repo=self._policy_repo,
                clarification_manager=self._clarification_mgr,
            )
            self._response_builder = GroundedResponseBuilder(
                valid_product_ids=lexicon.product_ids,
                valid_policy_sections=all_policy_sections,
            )
            self._safety_gate = PreliminaryFactSafetyGate(
                product_repo=self._product_repo,
                policy_repo=self._policy_repo,
                valid_product_ids=lexicon.product_ids,
            )
            self._initialized = True

    @property
    def state_manager(self) -> ConversationStateManager:
        self._ensure_initialized()
        assert self._state_mgr is not None
        return self._state_mgr

    def create_conversation(
        self,
        *,
        conversation_id: str | None = None,
        session_token: str | None = None,
    ) -> ConversationCreateResponse:
        self._ensure_initialized()
        assert self._state_mgr is not None
        cid = (conversation_id or f"C-{uuid.uuid4().hex[:10].upper()}").strip()
        tok = (session_token or secrets.token_urlsafe(24)).strip()
        state = self._state_mgr.create_session(cid, session_token=tok)
        return ConversationCreateResponse(conversation_id=cid, session_token=tok, state=state)

    def get_conversation(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> ConversationState:
        self._ensure_initialized()
        assert self._state_mgr is not None
        st = self._state_mgr.get_session(conversation_id, session_token=session_token, require_exists=True)
        assert st is not None
        return st

    def list_conversation_messages(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> ConversationMessagesResponse:
        self._ensure_initialized()
        assert self._state_mgr is not None
        msgs = self._state_mgr.repository.list_messages(conversation_id, session_token=session_token)
        return ConversationMessagesResponse(
            conversation_id=conversation_id,
            total_turns=len(msgs),
            messages=msgs,
        )

    def delete_conversation(
        self,
        conversation_id: str,
        *,
        session_token: str | None = None,
    ) -> ConversationDeleteResponse:
        self._ensure_initialized()
        assert self._state_mgr is not None
        deleted = self._state_mgr.repository.delete_conversation(conversation_id, session_token=session_token)
        return ConversationDeleteResponse(conversation_id=conversation_id, deleted=deleted)

    def status(self) -> DecisionStatusResponse:
        self._ensure_initialized()
        assert self._intel_svc is not None and self._state_mgr is not None
        intel_st = self._intel_svc.status()
        return DecisionStatusResponse(
            ready=True,
            phase="phase-4-decision-engine",
            supported_actions=[a.value for a in FinalAction],
            supported_reason_codes=[rc.value for rc in DecisionReasonCode],
            preliminary_safety_gate_active=True,
            llm_inference_active=False,
            stored_conversations_count=self._state_mgr.repository.count_conversations(),
            intelligence_ready=intel_st.ready,
            retrieval_ready=intel_st.retrieval_ready,
        )

    def handle_turn(
        self,
        *,
        user_query: str,
        conversation_id: str | None = None,
        turn: int | None = None,
        question_id: str | None = None,
        session_token: str | None = None,
        enforce_session_token_on_create: bool = False,
        retrieval_mode: RetrievalModeLiteral = "hybrid_constrained",
    ) -> AssistantTurnResult:
        t_start = time.perf_counter()
        self._ensure_initialized()
        assert (
            self._intel_svc is not None
            and self._state_mgr is not None
            and self._variant_engine is not None
            and self._sufficiency_analyzer is not None
            and self._decision_engine is not None
            and self._response_builder is not None
            and self._safety_gate is not None
        )

        cid = (conversation_id or f"C-{uuid.uuid4().hex[:10].upper()}").strip()
        qid = (question_id or f"Q-{uuid.uuid4().hex[:10].upper()}").strip()

        # Check if conversation already exists; if creating via interactive API without token, issue one
        existing_state = self._state_mgr.repository.get_state(
            cid, session_token=session_token, require_exists=False
        )
        effective_token = session_token
        if existing_state is None and enforce_session_token_on_create and not effective_token:
            effective_token = secrets.token_urlsafe(24)

        prior_state = existing_state or ConversationState(
            conversation_id=cid,
            current_turn=0,
            dataset_checksum=self._state_mgr._dataset_checksum,
        )

        # 1. Phase 3 Query Planning (context-aware + isolated single-turn delta)
        t_parse0 = time.perf_counter()
        planner = self._intel_svc.planner
        prev_p3 = prior_state.to_previous_conversation_state()
        raw_plan = planner.plan(user_query, previous_state=prev_p3)
        isolated_plan = raw_plan if prev_p3 is None else planner.plan(user_query, previous_state=None)

        # 2. Context Reference Resolution, Topic Transition & Structured Constraint Inheritance
        prepared = self._state_mgr.prepare_turn(
            prior_state=prior_state,
            turn=turn,
            raw_plan=raw_plan,
            isolated_turn_plan=isolated_plan,
        )
        # Re-validate merged effective_plan
        revalidated = planner._validator.validate(prepared.effective_plan)
        plan = prepared.effective_plan.model_copy(update={"validation": revalidated})
        prepared.effective_plan = plan
        parse_ms = round((time.perf_counter() - t_parse0) * 1000.0, 3)

        # 3. Phase 2 Hybrid Retrieval
        t_ret0 = time.perf_counter()
        retrieval_failed = False
        product_result: RetrievalResult | None = None
        policy_result: PolicyRetrievalResult | None = None

        try:
            product_result, policy_result = self._execute_retrieval(
                plan=plan,
                transition=prepared.transition,
                retrieval_mode=retrieval_mode,
            )
        except Exception:
            retrieval_failed = True
        ret_ms = round((time.perf_counter() - t_ret0) * 1000.0, 3)

        # 4. Variant Fact Agreement & Evidence Sufficiency Analysis
        t_dec0 = time.perf_counter()
        relevant_products, variant_report = self._variant_engine.evaluate(
            plan=plan,
            retrieval=product_result,
        )
        sufficiency = self._sufficiency_analyzer.analyze(
            plan=plan,
            resolved_context=prepared.resolved_context,
            product_retrieval=product_result,
            policy_retrieval=policy_result,
            variant_report=variant_report,
            transition=prepared.transition,
            retrieval_failed=retrieval_failed,
        )

        # 5. Deterministic Action Decision
        decision: DecisionResult = self._decision_engine.decide(
            plan=plan,
            prior_state=prior_state,
            resolved_context=prepared.resolved_context,
            product_retrieval=product_result,
            policy_retrieval=policy_result,
            sufficiency=sufficiency,
            relevant_products=relevant_products,
            variant_report=variant_report,
        )

        # 6. Grounded Response Composition & Preliminary Fact Safety Gate
        draft = self._response_builder.build(plan=plan, decision=decision)
        conv_queries = [*prior_state.user_queries, user_query]
        total_ms = round((time.perf_counter() - t_start) * 1000.0, 3)

        record, gate_report = self._safety_gate.verify_and_serialize(
            question_id=qid,
            draft=draft,
            conversation_queries=conv_queries,
            latency_ms=total_ms,
            tokens_in=0,
            tokens_out=0,
        )
        dec_ms = round((time.perf_counter() - t_dec0) * 1000.0, 3)

        # 7. Persist Pending Clarification (when action == clarify and >= 2 candidates exist) & Update Conversation State
        pending_clar: PendingClarification | None = None
        if record.action == FinalAction.CLARIFY and len(decision.selected_products) >= 2:
            orig_facts = [
                rf.field for rf in plan.requested_facts if rf.source_span != "implicit_product_lookup"
            ] or [rf.field for rf in plan.requested_facts] or ["price_inr", "stock_status"]
            pending_clar = self._clarification_mgr.build_pending_clarification(
                original_query=user_query,
                requested_facts=orig_facts,
                candidates=decision.selected_products,
                clarification_question=record.answer_text,
                active_constraints=plan.hard_constraints,
                turn=prepared.effective_turn,
            )

        comp_ids = [p.product_id for p in decision.comparison_pairs]
        updated_state = self._state_mgr.commit_turn(
            prepared=prepared,
            record=record,
            reason_code=decision.reason_code.value,
            selected_products=decision.selected_products,
            displayed_product_ids=list(record.cited_product_ids),
            pending_clarification=pending_clar,
            comparison_target_ids=comp_ids,
            session_token=effective_token,
        )

        # Refresh final measured latency including state commit check (record retains verified serialization)
        final_total_ms = round((time.perf_counter() - t_start) * 1000.0, 3)
        diagnostics = TurnDiagnostics(
            conversation_id=cid,
            turn=prepared.effective_turn,
            topic_transition=prepared.transition,
            resolved_context=prepared.resolved_context,
            constraint_operations=prepared.constraint_outcome.operations,
            effective_plan=plan,
            evidence_sufficiency=sufficiency,
            variant_agreement=variant_report,
            reason_code=decision.reason_code,
            rule_trace=decision.rule_trace,
            safety_gate=gate_report,
            parsing_latency_ms=parse_ms,
            retrieval_latency_ms=ret_ms,
            decision_and_composition_latency_ms=dec_ms,
            total_latency_ms=final_total_ms,
        )
        return AssistantTurnResult(
            response=record,
            conversation_id=cid,
            turn=prepared.effective_turn,
            session_token=effective_token,
            state=updated_state,
            diagnostics=diagnostics,
        )

    def _execute_retrieval(
        self,
        *,
        plan: QueryPlan,
        transition: TopicTransitionType,
        retrieval_mode: RetrievalModeLiteral,
    ) -> tuple[RetrievalResult | None, PolicyRetrievalResult | None]:
        assert self._intel_svc is not None
        retrieval_svc = self._intel_svc.retrieval_service
        all_intents = {plan.primary_intent, *plan.secondary_intents}

        policy_result: PolicyRetrievalResult | None = None
        product_result: RetrievalResult | None = None

        should_run_policy = (
            QueryIntent.POLICY_QUERY in all_intents
            or QueryIntent.PRODUCT_POLICY_QUERY in all_intents
            or bool(plan.policy_topics)
            or any(u.policy_redirect_section is not None for u in plan.unsupported_signals)
            or plan.warranty_interpretation.missing_attribute_policy_section is not None
        )
        if should_run_policy:
            cat_hint = plan.hard_constraints.sub_category or plan.hard_constraints.category
            pol_mode = (
                retrieval_mode
                if retrieval_mode in ("hybrid", "exact_only", "lexical_fts5", "semantic_faiss")
                else "hybrid"
            )
            policy_result = retrieval_svc.retrieve_policies(
                PolicyRetrievalQuery(
                    query=plan.original_query,
                    limit=5,
                    product_category_hint=cat_hint,
                    mode=pol_mode,  # type: ignore[arg-type]
                )
            )

        is_pure_policy = (
            transition == TopicTransitionType.INDEPENDENT_POLICY_QUESTION
            and not any(e.entity_type in ("product_id", "brand", "product_line") for e in plan.resolved_entities)
        )
        has_blocking_ooc = any(
            u.reason_code
            in (
                "UNSUPPORTED_PRODUCT_CATEGORY",
                "EXTERNAL_RETAILER_PRODUCT",
                "ACCOUNT_OR_ORDER_SPECIFIC",
                "PAYMENT_OR_CHECKOUT_EXECUTION",
                "FABRICATION_REQUEST",
            )
            and u.policy_redirect_section is None
            for u in plan.unsupported_signals
        )

        if is_pure_policy or plan.validation.contradictions or has_blocking_ooc:
            return None, policy_result

        if plan.comparison is not None and len(plan.comparison.targets) >= 2:
            side_results: list[ComparisonSideResult] = []
            interleaved: list[ProductCandidate] = []
            all_elig: set[str] = set()
            total_lat = 0.0
            last_diag = RetrievalDiagnostics()

            for target in plan.comparison.targets:
                b_res = retrieval_svc.retrieve_products(
                    RetrievalQuery(
                        query=f"{plan.original_query} {target.source_span}",
                        limit=10,
                        mode=retrieval_mode,
                        auto_extract_constraints=False,
                        constraints=target.constraints,
                        detect_comparisons=False,
                    )
                )
                total_lat += b_res.latency_ms
                last_diag = b_res.diagnostics
                all_elig.update(b_res.eligible_product_ids)
                side_results.append(
                    ComparisonSideResult(
                        target_label=target.label,
                        effective_constraints=target.constraints,
                        eligible_count=b_res.eligible_candidate_count,
                        eligible_product_ids=b_res.eligible_product_ids,
                        candidates=b_res.ranked_candidates,
                        ambiguity=b_res.ambiguity,
                    )
                )
                if b_res.ranked_candidates:
                    interleaved.append(b_res.ranked_candidates[0])

            dedup_cands: list[ProductCandidate] = []
            seen_ids: set[str] = set()
            for idx, cand in enumerate(interleaved, start=1):
                if cand.product_id not in seen_ids:
                    seen_ids.add(cand.product_id)
                    dedup_cands.append(cand.model_copy(update={"rank": idx}))

            product_result = RetrievalResult(
                original_query=plan.original_query,
                normalized_query=plan.normalized_query,
                decomposed_query=plan.decomposed_query,
                tokens=plan.normalized_query.split(),
                resolved_entities=plan.resolved_entities,
                applied_constraints=plan.hard_constraints,
                requested_attribute_keys=[rf.field for rf in plan.requested_facts],
                eligible_candidate_count=len(all_elig),
                eligible_product_ids=sorted(all_elig),
                ranked_candidates=dedup_cands,
                comparison_targets=side_results,
                ambiguity=compute_ambiguity_summary([c.product for c in dedup_cands]),
                category_gate=plan.category_gate,
                retrieval_mode=retrieval_mode,
                latency_ms=round(total_lat, 3),
                diagnostics=last_diag,
            )
            return product_result, policy_result

        if plan.alternative_constraint_groups:
            ag = plan.alternative_constraint_groups[0]
            union_elig: set[str] = set()
            merged_cands: list[ProductCandidate] = []
            seen_pids: set[str] = set()
            total_lat = 0.0
            last_diag = RetrievalDiagnostics()
            for alt_val in ag.acceptable_values:
                bc = plan.hard_constraints.model_copy(deep=True)
                if ag.field == "brand":
                    bc.brand = str(alt_val)
                else:
                    bc.attribute_constraints = [
                        ac for ac in bc.attribute_constraints if ac.key != ag.field
                    ] + [AttributeConstraint(key=ag.field, op="eq", value=alt_val, source_span=ag.source_span)]
                b_res = retrieval_svc.retrieve_products(
                    RetrievalQuery(
                        query=plan.original_query,
                        limit=10,
                        mode=retrieval_mode,
                        auto_extract_constraints=False,
                        constraints=bc,
                        superlative=plan.superlative,
                        detect_comparisons=False,
                    )
                )
                total_lat += b_res.latency_ms
                last_diag = b_res.diagnostics
                union_elig.update(b_res.eligible_product_ids)
                for cand in b_res.ranked_candidates:
                    if cand.product_id not in seen_pids:
                        seen_pids.add(cand.product_id)
                        merged_cands.append(cand)

            reindexed = [
                cand.model_copy(update={"rank": i})
                for i, cand in enumerate(merged_cands[:20], start=1)
            ]
            product_result = RetrievalResult(
                original_query=plan.original_query,
                normalized_query=plan.normalized_query,
                decomposed_query=plan.decomposed_query,
                tokens=plan.normalized_query.split(),
                resolved_entities=plan.resolved_entities,
                applied_constraints=plan.hard_constraints,
                applied_superlative=plan.superlative,
                requested_attribute_keys=[rf.field for rf in plan.requested_facts],
                eligible_candidate_count=len(union_elig),
                eligible_product_ids=sorted(union_elig),
                ranked_candidates=reindexed,
                ambiguity=compute_ambiguity_summary([c.product for c in reindexed]),
                category_gate=plan.category_gate,
                retrieval_mode=retrieval_mode,
                latency_ms=round(total_lat, 3),
                diagnostics=last_diag,
            )
            return product_result, policy_result

        product_result = retrieval_svc.retrieve_products(
            RetrievalQuery(
                query=plan.original_query,
                limit=25,
                mode=retrieval_mode,
                auto_extract_constraints=False,
                constraints=plan.hard_constraints,
                superlative=plan.superlative,
                detect_comparisons=False,
            )
        )
        return product_result, policy_result


_ASSISTANT_CACHE: dict[tuple[str, str, str, str, str], ShoppingAssistantService] = {}
_ASSISTANT_CACHE_LOCK = threading.Lock()


def get_cached_shopping_assistant_service(
    *,
    db_path: Path,
    conversations_db_path: Path,
    indexes_dir: Path,
    models_dir: Path,
    embedding_model_name: str = "all-MiniLM-L6-v2",
) -> ShoppingAssistantService:
    key = (
        str(db_path.resolve()),
        str(conversations_db_path.resolve()),
        str(indexes_dir.resolve()),
        str(models_dir.resolve()),
        embedding_model_name,
    )
    if key not in _ASSISTANT_CACHE:
        with _ASSISTANT_CACHE_LOCK:
            if key not in _ASSISTANT_CACHE:
                _ASSISTANT_CACHE[key] = ShoppingAssistantService(
                    db_path=db_path,
                    conversations_db_path=conversations_db_path,
                    indexes_dir=indexes_dir,
                    models_dir=models_dir,
                    embedding_model_name=embedding_model_name,
                )
    return _ASSISTANT_CACHE[key]
