"""IntelligenceService bridging validated QueryPlans into Phase 2 Product & Policy Retrieval."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from app.core.exceptions import DatabaseNotReadyError
from app.intelligence.ambiguity_detector import AmbiguityDetector
from app.intelligence.attribute_registry import AttributeRegistry, TOP_LEVEL_FACT_FIELDS, get_cached_attribute_registry
from app.intelligence.contracts import (
    ExclusionConstraint,
    IntelligenceAnalyzeResponse,
    IntelligenceParseRequest,
    IntelligenceStatusResponse,
    PreviousConversationState,
    QueryIntent,
    QueryLanguage,
    QueryPlan,
    SoftPreference,
)
from app.intelligence.expression_lexicon import EXPRESSION_GROUPS, total_bilingual_pattern_count
from app.intelligence.policy_topic_registry import PolicyTopicRegistry
from app.intelligence.query_planner import QueryPlanner
from app.retrieval import RetrievalService, get_cached_retrieval_service
from app.retrieval.contracts import (
    AmbiguitySummary,
    AttributeConstraint,
    ComparisonSideResult,
    PolicyRetrievalQuery,
    PolicyRetrievalResult,
    ProductCandidate,
    ProductConstraints,
    RetrievalDiagnostics,
    RetrievalQuery,
    RetrievalResult,
)
from app.retrieval.diagnostics import compute_ambiguity_summary
from app.schemas.api import ProductOut


def _product_violates_exclusion(product: ProductOut, ex: ExclusionConstraint) -> bool:
    val_low = str(ex.excluded_value).lower()
    if ex.field == "product_id":
        return product.product_id.lower() == val_low
    if ex.field == "brand":
        return product.brand.lower() == val_low
    if ex.field == "colour":
        return str(product.attributes.get("colour", "")).lower() == val_low
    if ex.field == "material":
        for mk in ("material", "upper_material", "sole_material", "blade_material", "handle_material", "plate_material"):
            if str(product.attributes.get(mk, "")).lower() == val_low:
                return True
        return False
    if ex.field in product.attributes:
        aval = product.attributes[ex.field]
        if ex.excluded_value == "any_fragrance" or ex.excluded_value == "any_warranty":
            return aval is not None and aval != "" and aval != 0
        if isinstance(aval, bool) and isinstance(ex.excluded_value, bool):
            return aval is ex.excluded_value
        return str(aval).lower() == val_low
    return False


def _product_matches_soft_preferences(product: ProductOut, prefs: list[SoftPreference]) -> int:
    hits = 0
    for sp in prefs:
        if not sp.is_verifiable_field or sp.preferred_value is None:
            continue
        target = str(sp.preferred_value).lower()
        if sp.dimension == "brand" and product.brand.lower() == target:
            hits += 1
        elif sp.dimension == "colour" and str(product.attributes.get("colour", "")).lower() == target:
            hits += 1
        elif sp.dimension == "material" and str(product.attributes.get("material", "")).lower() == target:
            hits += 1
    return hits


class IntelligenceService:
    """Cached transport-independent coordinator for Phase 3 query planning and Phase 2 retrieval execution."""

    def __init__(
        self,
        *,
        db_path: Path,
        indexes_dir: Path,
        models_dir: Path,
        embedding_model_name: str = "all-MiniLM-L6-v2",
    ) -> None:
        self._db_path = db_path.resolve()
        self._indexes_dir = indexes_dir.resolve()
        self._models_dir = models_dir.resolve()
        self._model_name = embedding_model_name
        self._init_lock = threading.RLock()
        self._planner: QueryPlanner | None = None
        self._retrieval_svc: RetrievalService | None = None

    def _ensure_initialized(self) -> tuple[QueryPlanner, RetrievalService]:
        if self._planner is not None and self._retrieval_svc is not None:
            return self._planner, self._retrieval_svc
        with self._init_lock:
            if not self._db_path.is_file():
                raise DatabaseNotReadyError(
                    f"SQLite database does not exist at {self._db_path}. Run scripts/prepare_data.py first.",
                    details={"db_path": str(self._db_path)},
                )
            if self._retrieval_svc is None:
                self._retrieval_svc = get_cached_retrieval_service(
                    db_path=self._db_path,
                    indexes_dir=self._indexes_dir,
                    models_dir=self._models_dir,
                    embedding_model_name=self._model_name,
                )
            if self._planner is None:
                attr_reg: AttributeRegistry = get_cached_attribute_registry(self._db_path)
                pol_reg = PolicyTopicRegistry()
                r_svc = self._retrieval_svc
                self._planner = QueryPlanner(
                    lexicon=self._retrieval_svc.product_engine.lexicon,
                    attribute_registry=attr_reg,
                    policy_registry=pol_reg,
                    policy_search_fn=lambda q_text: r_svc.retrieve_policies(
                        PolicyRetrievalQuery(query=q_text, limit=3, mode="hybrid")
                    ),
                )
            return self._planner, self._retrieval_svc

    @property
    def planner(self) -> QueryPlanner:
        pl, _ = self._ensure_initialized()
        return pl

    @property
    def retrieval_service(self) -> RetrievalService:
        _, rs = self._ensure_initialized()
        return rs

    def parse(
        self,
        query: str,
        *,
        previous_state: PreviousConversationState | None = None,
    ) -> QueryPlan:
        planner, _ = self._ensure_initialized()
        return planner.plan(query, previous_state=previous_state)

    def analyze(self, request: IntelligenceParseRequest) -> IntelligenceAnalyzeResponse:
        t_all = time.perf_counter()
        planner, retrieval_svc = self._ensure_initialized()

        plan = planner.plan(request.query, previous_state=request.previous_state)
        parse_ms = plan.parsing_latency_ms

        t_ret0 = time.perf_counter()
        all_intents = [plan.primary_intent] + plan.secondary_intents

        product_result: RetrievalResult | None = None
        policy_result: PolicyRetrievalResult | None = None

        # 1. Execute Policy Retrieval when policy topics, redirects, or policy intents exist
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
                request.retrieval_mode
                if request.retrieval_mode in ("hybrid", "exact_only", "lexical_fts5", "semantic_faiss")
                else "hybrid"
            )
            policy_result = retrieval_svc.retrieve_policies(
                PolicyRetrievalQuery(
                    query=plan.original_query,
                    limit=min(request.limit, 10),
                    product_category_hint=cat_hint,
                    mode=pol_mode,  # type: ignore[arg-type]
                )
            )

        # 2. Execute Product Retrieval (supplying pre-validated plan constraints directly — no duplicate extraction!)
        is_pure_policy = (
            plan.primary_intent == QueryIntent.POLICY_QUERY
            and QueryIntent.PRODUCT_POLICY_QUERY not in all_intents
            and not any(e.entity_type in ("product_id", "brand", "product_line") for e in plan.resolved_entities)
        )
        has_blocking_ooc = any(
            u.reason_code in ("UNSUPPORTED_PRODUCT_CATEGORY", "EXTERNAL_RETAILER_PRODUCT", "ACCOUNT_OR_ORDER_SPECIFIC", "PAYMENT_OR_CHECKOUT_EXECUTION")
            and u.policy_redirect_section is None
            for u in plan.unsupported_signals
        )

        if not is_pure_policy:
            if plan.validation.contradictions or has_blocking_ooc:
                # Contradictory constraints or blocked out-of-catalogue category -> deterministic empty eligible set
                product_result = RetrievalResult(
                    original_query=plan.original_query,
                    normalized_query=plan.normalized_query,
                    decomposed_query=plan.decomposed_query,
                    tokens=plan.normalized_query.split(),
                    resolved_entities=plan.resolved_entities,
                    applied_constraints=plan.hard_constraints,
                    applied_superlative=plan.superlative,
                    requested_attribute_keys=[rf.field for rf in plan.requested_facts],
                    eligible_candidate_count=0,
                    eligible_product_ids=[],
                    ranked_candidates=[],
                    superlative_tie_product_ids=[],
                    comparison_targets=[],
                    ambiguity=AmbiguitySummary(),
                    category_gate=plan.category_gate,
                    retrieval_mode=request.retrieval_mode,
                    latency_ms=0.0,
                    diagnostics=RetrievalDiagnostics(
                        fts5_available=retrieval_svc.product_engine.lexical_engine.fts5_available,
                        semantic_available=retrieval_svc.product_engine.semantic_engine.ensure_loaded(),
                    ),
                )
            elif plan.comparison is not None and len(plan.comparison.targets) >= 2:
                product_result = self._execute_comparison_plan(
                    plan=plan,
                    retrieval_svc=retrieval_svc,
                    limit=request.limit,
                    mode=request.retrieval_mode,
                )
            elif plan.alternative_constraint_groups:
                product_result = self._execute_alternative_groups_plan(
                    plan=plan,
                    retrieval_svc=retrieval_svc,
                    limit=request.limit,
                    mode=request.retrieval_mode,
                )
            else:
                # Fetch slightly wider pool if exclusions or soft preferences need post-filtering/re-ordering
                fetch_lim = min(50, max(request.limit * 3, 25)) if (plan.exclusions or plan.soft_preferences) else request.limit
                raw_res = retrieval_svc.retrieve_products(
                    RetrievalQuery(
                        query=plan.original_query,
                        limit=fetch_lim,
                        mode=request.retrieval_mode,
                        auto_extract_constraints=False,
                        constraints=plan.hard_constraints,
                        superlative=plan.superlative,
                        detect_comparisons=False,
                    )
                )
                product_result = self._apply_exclusions_and_preferences(
                    result=raw_res,
                    plan=plan,
                    limit=request.limit,
                )

        # 3. Post-retrieval factual vs identity variant agreement analysis
        agreements = []
        if product_result is not None and product_result.ranked_candidates:
            sample_products = [c.product for c in product_result.ranked_candidates]
            agreements, post_ambig = AmbiguityDetector.evaluate_variant_fact_agreement(
                sample_products,
                plan.requested_facts,
            )
            existing_codes = {a.code for a in plan.ambiguity_signals}
            new_ambig = list(plan.ambiguity_signals) + [
                s for s in post_ambig if s.code not in existing_codes
            ]
            plan = plan.model_copy(update={"ambiguity_signals": new_ambig})

        ret_ms = round((time.perf_counter() - t_ret0) * 1000.0, 3)
        tot_ms = round((time.perf_counter() - t_all) * 1000.0, 3)

        return IntelligenceAnalyzeResponse(
            plan=plan,
            product_retrieval=product_result,
            policy_retrieval=policy_result,
            variant_fact_agreement=agreements,
            parsing_latency_ms=parse_ms,
            retrieval_latency_ms=ret_ms,
            total_latency_ms=tot_ms,
        )

    def _execute_comparison_plan(
        self,
        *,
        plan: QueryPlan,
        retrieval_svc: RetrievalService,
        limit: int,
        mode: str,
    ) -> RetrievalResult:
        assert plan.comparison is not None
        side_results: list[ComparisonSideResult] = []
        interleaved: list[ProductCandidate] = []
        all_elig_ids: set[str] = set()
        total_lat = 0.0
        last_diag = RetrievalDiagnostics()

        for target in plan.comparison.targets:
            b_res = retrieval_svc.retrieve_products(
                RetrievalQuery(
                    query=f"{plan.original_query} {target.source_span}",
                    limit=min(limit, 10),
                    mode=mode,  # type: ignore[arg-type]
                    auto_extract_constraints=False,
                    constraints=target.constraints,
                    detect_comparisons=False,
                )
            )
            b_res = self._apply_exclusions_and_preferences(result=b_res, plan=plan, limit=min(limit, 10))
            total_lat += b_res.latency_ms
            last_diag = b_res.diagnostics
            all_elig_ids.update(b_res.eligible_product_ids)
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

        seen_pids: set[str] = set()
        max_len = max((len(sr.candidates) for sr in side_results), default=0)
        for idx in range(max_len):
            for sr in side_results:
                if idx < len(sr.candidates):
                    cand = sr.candidates[idx]
                    if cand.product_id not in seen_pids:
                        seen_pids.add(cand.product_id)
                        interleaved.append(cand.model_copy(update={"rank": len(interleaved) + 1}))

        final_cands = interleaved[:limit]
        ambig = compute_ambiguity_summary([c.product for c in final_cands])
        return RetrievalResult(
            original_query=plan.original_query,
            normalized_query=plan.normalized_query,
            decomposed_query=plan.decomposed_query,
            tokens=plan.normalized_query.split(),
            resolved_entities=plan.resolved_entities,
            applied_constraints=plan.hard_constraints,
            applied_superlative=None,
            requested_attribute_keys=[rf.field for rf in plan.requested_facts],
            eligible_candidate_count=len(all_elig_ids),
            eligible_product_ids=sorted(all_elig_ids),
            ranked_candidates=final_cands,
            superlative_tie_product_ids=[],
            comparison_targets=side_results,
            ambiguity=ambig,
            category_gate=plan.category_gate,
            retrieval_mode=mode,
            latency_ms=round(total_lat, 3),
            diagnostics=last_diag,
        )

    def _execute_alternative_groups_plan(
        self,
        *,
        plan: QueryPlan,
        retrieval_svc: RetrievalService,
        limit: int,
        mode: str,
    ) -> RetrievalResult:
        alt_grp = plan.alternative_constraint_groups[0]
        branch_results: list[RetrievalResult] = []
        for val in alt_grp.acceptable_values:
            bc = plan.hard_constraints.model_copy(deep=True)
            if alt_grp.field == "brand":
                bc.brand = str(val)
            else:
                bc.attribute_constraints = [
                    ac for ac in bc.attribute_constraints if ac.key != alt_grp.field
                ] + [AttributeConstraint(key=alt_grp.field, op="eq", value=val, source_span=alt_grp.source_span)]
            br = retrieval_svc.retrieve_products(
                RetrievalQuery(
                    query=plan.original_query,
                    limit=limit,
                    mode=mode,  # type: ignore[arg-type]
                    auto_extract_constraints=False,
                    constraints=bc,
                    superlative=plan.superlative,
                    detect_comparisons=False,
                )
            )
            branch_results.append(self._apply_exclusions_and_preferences(result=br, plan=plan, limit=limit))

        merged_cands: list[ProductCandidate] = []
        seen: set[str] = set()
        max_len = max((len(r.ranked_candidates) for r in branch_results), default=0)
        for pos in range(max_len):
            for br in branch_results:
                if pos < len(br.ranked_candidates):
                    c = br.ranked_candidates[pos]
                    if c.product_id not in seen:
                        seen.add(c.product_id)
                        merged_cands.append(c.model_copy(update={"rank": len(merged_cands) + 1}))

        union_elig = sorted({pid for br in branch_results for pid in br.eligible_product_ids})
        trimmed = merged_cands[:limit]
        base_r = branch_results[0]
        return base_r.model_copy(
            update={
                "eligible_candidate_count": len(union_elig),
                "eligible_product_ids": union_elig,
                "ranked_candidates": trimmed,
                "ambiguity": compute_ambiguity_summary([c.product for c in trimmed]),
                "latency_ms": round(sum(r.latency_ms for r in branch_results), 3),
            }
        )

    @staticmethod
    def _apply_exclusions_and_preferences(
        *,
        result: RetrievalResult,
        plan: QueryPlan,
        limit: int,
    ) -> RetrievalResult:
        cands = list(result.ranked_candidates)
        if plan.exclusions:
            cands = [
                c
                for c in cands
                if not any(_product_violates_exclusion(c.product, ex) for ex in plan.exclusions)
            ]

        if plan.soft_preferences and any(sp.is_verifiable_field for sp in plan.soft_preferences):
            # Boost verifiable soft-preference matches cleanly while preserving deterministic relative rank order
            cands.sort(
                key=lambda c: (-_product_matches_soft_preferences(c.product, plan.soft_preferences), c.rank)
            )

        reranked = [
            c.model_copy(update={"rank": idx})
            for idx, c in enumerate(cands[:limit], start=1)
        ]
        excluded_ids = {
            c.product_id
            for c in result.ranked_candidates
            if any(_product_violates_exclusion(c.product, ex) for ex in plan.exclusions)
        }
        elig_ids = [pid for pid in result.eligible_product_ids if pid not in excluded_ids]
        return result.model_copy(
            update={
                "ranked_candidates": reranked,
                "eligible_product_ids": elig_ids,
                "eligible_candidate_count": len(elig_ids) if result.eligible_product_ids else len(reranked),
                "requested_attribute_keys": [rf.field for rf in plan.requested_facts],
            }
        )

    def status(self) -> IntelligenceStatusResponse:
        planner, retrieval_svc = self._ensure_initialized()
        attr_stats = planner.attribute_registry.stats()
        pol_stats = planner.policy_registry.stats()
        ret_status = retrieval_svc.status()
        return IntelligenceStatusResponse(
            ready=True,
            supported_intents=[i.value for i in QueryIntent],
            supported_languages=[lang.value for lang in QueryLanguage],
            bilingual_expression_groups=len(EXPRESSION_GROUPS),
            bilingual_pattern_count=total_bilingual_pattern_count(),
            attribute_registry_count=attr_stats["total_attribute_keys"],
            top_level_fact_fields=list(TOP_LEVEL_FACT_FIELDS),
            policy_topic_count=pol_stats["total_topics"],
            supported_units=list(retrieval_svc.product_engine.lexicon.observed_units),
            retrieval_ready=ret_status.ready,
        )


_INTELLIGENCE_CACHE: dict[tuple[str, str, str, str], IntelligenceService] = {}
_CACHE_LOCK = threading.Lock()


def get_cached_intelligence_service(
    *,
    db_path: Path,
    indexes_dir: Path,
    models_dir: Path,
    embedding_model_name: str = "all-MiniLM-L6-v2",
) -> IntelligenceService:
    key = (
        str(db_path.resolve()),
        str(indexes_dir.resolve()),
        str(models_dir.resolve()),
        embedding_model_name,
    )
    if key not in _INTELLIGENCE_CACHE:
        with _CACHE_LOCK:
            if key not in _INTELLIGENCE_CACHE:
                _INTELLIGENCE_CACHE[key] = IntelligenceService(
                    db_path=db_path,
                    indexes_dir=indexes_dir,
                    models_dir=models_dir,
                    embedding_model_name=embedding_model_name,
                )
    return _INTELLIGENCE_CACHE[key]


def invalidate_intelligence_service_cache(
    *,
    db_path: Path | None = None,
    indexes_dir: Path | None = None,
) -> int:
    """Evict cached IntelligenceService instances when catalogue records or indexes change."""
    with _CACHE_LOCK:
        if db_path is None and indexes_dir is None:
            n = len(_INTELLIGENCE_CACHE)
            _INTELLIGENCE_CACHE.clear()
            return n
        db_s = str(db_path.resolve()) if db_path is not None else None
        idx_s = str(indexes_dir.resolve()) if indexes_dir is not None else None
        victim_keys = [
            k
            for k in _INTELLIGENCE_CACHE
            if (db_s is None or k[0] == db_s) and (idx_s is None or k[1] == idx_s)
        ]
        for k in victim_keys:
            _INTELLIGENCE_CACHE.pop(k, None)
        return len(victim_keys)
