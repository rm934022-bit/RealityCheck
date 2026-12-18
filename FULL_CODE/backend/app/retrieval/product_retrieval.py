"""Constraint-aware hybrid ProductRetrievalEngine preserving variants, superlatives, and comparisons."""

from __future__ import annotations

from pathlib import Path

from rapidfuzz import fuzz

from app.database.connection import sqlite_session
from app.repositories.product_repository import ProductRepository, _row_to_product_out
from app.retrieval.category_gate import CategoryGate
from app.retrieval.subject_grounding import extract_subject_tokens
from app.retrieval.constraints import ConstraintEvaluator, ConstraintExtractor
from app.retrieval.contracts import (
    AmbiguitySummary,
    CandidateSignalBreakdown,
    ComparisonSideResult,
    ConstraintValidationResult,
    ProductCandidate,
    ProductConstraints,
    ResolvedEntity,
    RetrievalDiagnostics,
    RetrievalQuery,
    RetrievalResult,
    SuperlativeSpec,
)
from app.retrieval.diagnostics import StageTimer, compute_ambiguity_summary
from app.retrieval.entity_resolver import EntityResolver
from app.retrieval.fuzzy_search import FuzzyAndNgramSearchEngine
from app.retrieval.lexical_search import LexicalSearchEngine
from app.retrieval.lexicon import CatalogueLexicon
from app.retrieval.normalizer import NormalizedQuery, QueryNormalizer
from app.retrieval.rank_fusion import FusedCandidateEntry, WeightedRankFuser
from app.retrieval.semantic_search import SemanticSearchEngine
from app.schemas.api import ProductOut


class ProductRetrievalEngine:
    """End-to-end hybrid product retrieval engine built over the Phase 1 SQLite repository."""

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
        self._product_repo = ProductRepository(self._db_path)
        self._normalizer = QueryNormalizer()
        self._lexicon = CatalogueLexicon.build_from_sqlite(self._db_path)
        self._entity_resolver = EntityResolver(self._lexicon)
        self._category_gate = CategoryGate(self._lexicon)
        self._constraint_extractor = ConstraintExtractor(self._lexicon)
        self._constraint_evaluator = ConstraintEvaluator(self._db_path)
        self._lexical_engine = LexicalSearchEngine(self._db_path, self._indexes_dir)
        self._fuzzy_engine = FuzzyAndNgramSearchEngine(self._db_path)
        self._semantic_engine = SemanticSearchEngine(
            db_path=self._db_path,
            indexes_dir=self._indexes_dir,
            models_dir=models_dir,
            model_name=embedding_model_name,
        )
        self._fuser = WeightedRankFuser()
        vocab: set[str] = set()
        for title_low in self._lexicon.title_lower_to_ids:
            vocab.update(w.strip("-_.") for w in title_low.split())
        for sc in self._lexicon.sub_category_to_category:
            vocab.update(w.strip("-_.") for w in sc.lower().split())
        self._catalogue_vocab_words: frozenset[str] = frozenset(w for w in vocab if len(w) >= 5)

    def _has_subject_catalogue_grounding(self, subject_tokens: list[str]) -> bool:
        """Verify unrecognized subject nouns actually exist in SQLite FTS5 or close title/subcategory vocabulary."""
        if not subject_tokens:
            return True
        if self._lexical_engine.has_conjunctive_product_match(subject_tokens):
            return True
        if len(subject_tokens) == 1 and len(subject_tokens[0]) >= 6:
            tok = subject_tokens[0]
            return any(
                abs(len(tok) - len(vw)) <= 2 and tok[0] == vw[0] and fuzz.ratio(tok, vw) >= 86.0
                for vw in self._catalogue_vocab_words
            )
        return False

    @property
    def lexicon(self) -> CatalogueLexicon:
        return self._lexicon

    @property
    def lexical_engine(self) -> LexicalSearchEngine:
        return self._lexical_engine

    @property
    def semantic_engine(self) -> SemanticSearchEngine:
        return self._semantic_engine

    def _hydrate_products_by_ids(self, product_ids: list[str]) -> dict[str, ProductOut]:
        if not product_ids:
            return {}
        out: dict[str, ProductOut] = {}
        # Batch parameterized IN queries (chunked well below SQLite variable cap 999)
        chunk_size = 400
        with sqlite_session(self._db_path, readonly=True) as conn:
            for start in range(0, len(product_ids), chunk_size):
                chunk = product_ids[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE p.product_id IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
                for r in rows:
                    p = _row_to_product_out(r)
                    out[p.product_id] = p
        return out

    def retrieve(self, request: RetrievalQuery) -> RetrievalResult:
        timer = StageTimer()
        warnings: list[str] = []

        # 1. Query Normalization
        norm = self._normalizer.normalize(request.query)
        norm_ms = timer.mark("normalization")

        # Handle empty or punctuation-only queries cleanly
        if not norm.normalized_query:
            total = timer.total_ms()
            diag = RetrievalDiagnostics(
                normalization_ms=norm_ms,
                total_latency_ms=total,
                fts5_available=self._lexical_engine.fts5_available,
                semantic_available=self._semantic_engine.ensure_loaded(),
                embedding_model_id=self._semantic_engine.provider.info.model_id
                if self._semantic_engine.provider.is_available
                else None,
            )
            return RetrievalResult(
                original_query=request.query,
                normalized_query="",
                decomposed_query="",
                tokens=[],
                resolved_entities=[],
                applied_constraints=request.constraints or ProductConstraints(),
                applied_superlative=request.superlative,
                requested_attribute_keys=[],
                eligible_candidate_count=0,
                eligible_product_ids=[],
                ranked_candidates=[],
                superlative_tie_product_ids=[],
                comparison_targets=[],
                ambiguity=AmbiguitySummary(),
                category_gate=self._category_gate.evaluate(norm, []),
                retrieval_mode=request.mode,
                latency_ms=total,
                diagnostics=diag,
            )

        # 2. Entity Resolution & Category Gate
        resolved_entities = self._entity_resolver.resolve(norm)
        cat_gate = self._category_gate.evaluate(norm, resolved_entities)
        ent_ms = timer.mark("entity_resolution")

        # 3. Constraint Extraction & Eligible Candidate Set Computation
        use_constrained = request.mode == "hybrid_constrained" or request.constraints is not None
        if request.auto_extract_constraints and request.mode == "hybrid_constrained":
            extracted = self._constraint_extractor.extract(
                normalized=norm,
                resolved_entities=resolved_entities,
                category_gate=cat_gate,
                explicit_constraints=request.constraints,
                explicit_superlative=request.superlative,
                detect_comparisons=request.detect_comparisons,
            )
            active_constraints = extracted.constraints
            active_superlative = extracted.superlative
            requested_attr_keys = extracted.requested_attribute_keys
            comparison_branches = extracted.comparison_branches
        else:
            active_constraints = request.constraints or ProductConstraints()
            active_superlative = request.superlative
            requested_attr_keys = []
            comparison_branches = []

        eligible_set: set[str] | None = None
        eligible_list: list[str] = []

        has_taxonomy_or_id_constraint = bool(
            active_constraints.exact_product_id
            or active_constraints.exact_title
            or active_constraints.category
            or active_constraints.sub_category
            or active_constraints.sub_categories
            or active_constraints.brand
            or active_constraints.product_line
        )
        if (
            request.mode == "hybrid_constrained"
            and cat_gate.status == "unsupported_type"
            and not has_taxonomy_or_id_constraint
        ):
            eligible_set = set()
            eligible_list = []
        elif (
            request.mode == "hybrid_constrained"
            and cat_gate.status == "insufficient_evidence"
            and not has_taxonomy_or_id_constraint
            and not any(e.entity_type in ("product_id", "brand", "product_line", "category", "sub_category") for e in resolved_entities)
            and (subj_toks := extract_subject_tokens(norm.content_tokens, resolved_entities, cat_gate))
            and not self._has_subject_catalogue_grounding(subj_toks)
        ):
            eligible_set = set()
            eligible_list = []
        elif use_constrained and active_constraints.has_hard_constraints:
            eligible_list = self._constraint_evaluator.get_eligible_product_ids(active_constraints)
            eligible_set = set(eligible_list)
        else:
            eligible_list = sorted(self._lexicon.product_ids)

        filter_ms = timer.mark("constraint_filtering")

        # 4. Comparison Target Independent Retrieval (Section 19)
        comparison_results: list[ComparisonSideResult] = []
        if comparison_branches:
            for branch_label, branch_constraints in comparison_branches:
                b_ids = self._constraint_evaluator.get_eligible_product_ids(branch_constraints)
                b_set = set(b_ids)
                b_fused, _, _, _, _, _ = self._run_channels_and_fuse(
                    norm=norm,
                    resolved_entities=resolved_entities,
                    mode=request.mode,
                    eligible_set=b_set,
                    pool_size=max(request.limit, 20),
                    warnings=warnings,
                )
                # Ensure all eligible variants on a tight entity branch remain represented
                b_ordered_ids = [e.item_id for e in b_fused]
                for bid in b_ids:
                    if bid not in b_ordered_ids:
                        b_ordered_ids.append(bid)
                b_hydrated = self._hydrate_products_by_ids(b_ordered_ids)
                b_all_products = [b_hydrated[i] for i in b_ids if i in b_hydrated]
                b_ambiguity = compute_ambiguity_summary(b_all_products)

                b_candidates = self._build_product_candidates(
                    fused_entries=b_fused,
                    fallback_ids=b_ids,
                    hydrated=b_hydrated,
                    constraints=branch_constraints,
                    limit=min(request.limit, 10),
                )
                comparison_results.append(
                    ComparisonSideResult(
                        target_label=branch_label,
                        effective_constraints=branch_constraints,
                        eligible_count=len(b_ids),
                        eligible_product_ids=b_ids if request.include_all_eligible_ids else [],
                        candidates=b_candidates,
                        ambiguity=b_ambiguity,
                    )
                )

        # 5. Primary Multi-Channel Retrieval & Fusion
        pool_size = max(request.limit * 5, 50)
        fused_entries, lex_ms, fz_ms, ng_ms, q_emb_ms, sem_ms = self._run_channels_and_fuse(
            norm=norm,
            resolved_entities=resolved_entities,
            mode=request.mode,
            eligible_set=eligible_set,
            pool_size=pool_size,
            warnings=warnings,
        )
        _ = timer.mark("channels_executed")

        # Determine effective mode label (explicitly reporting fallback if semantic was unavailable)
        effective_mode: str = request.mode
        if request.mode in ("hybrid", "hybrid_constrained", "semantic_faiss") and not self._semantic_engine.ensure_loaded():
            if request.mode != "semantic_faiss":
                effective_mode = f"{request.mode}_lexical_fuzzy_fallback"
            else:
                effective_mode = "semantic_unavailable"

        # 6. Superlative Evaluation over Complete Eligible Set (Section 18) OR Variant-Preserving Ranking
        superlative_ties: list[str] = []
        if comparison_results:
            # Interleave top candidates from each comparison target deterministically so both targets are returned
            merged_candidates: list[ProductCandidate] = []
            seen_cids: set[str] = set()
            max_branch_len = max((len(cr.candidates) for cr in comparison_results), default=0)
            for pos in range(max_branch_len):
                for cr in comparison_results:
                    if pos < len(cr.candidates):
                        cand = cr.candidates[pos]
                        if cand.product_id not in seen_cids:
                            seen_cids.add(cand.product_id)
                            merged_candidates.append(
                                cand.model_copy(update={"rank": len(merged_candidates) + 1})
                            )
            ranked_candidates = merged_candidates[: request.limit]
            comp_union_ids = sorted({pid for cr in comparison_results for pid in (cr.eligible_product_ids or [c.product_id for c in cr.candidates])})
            comp_hydrated = self._hydrate_products_by_ids(comp_union_ids)
            ambiguity = compute_ambiguity_summary([comp_hydrated[i] for i in comp_union_ids if i in comp_hydrated])
            eligible_count = len(comp_union_ids)
            eligible_out_ids = comp_union_ids if request.include_all_eligible_ids else []
        elif active_superlative is not None and (eligible_set is None or len(eligible_set) > 0):
            # Evaluate superlative strictly over the eligible candidate set (narrowed to category/lexical hits when unconstrained)
            target_sup_ids = (
                eligible_list
                if (eligible_set is not None)
                else [e.item_id for e in fused_entries[:200]]
            )
            hydrated_all = self._hydrate_products_by_ids(target_sup_ids)
            ordered_sup_products, superlative_ties = self._rank_by_superlative(
                products=[hydrated_all[pid] for pid in target_sup_ids if pid in hydrated_all],
                spec=active_superlative,
            )
            fused_by_id = {e.item_id: e for e in fused_entries}
            ranked_candidates = []
            for rank_idx, prod in enumerate(ordered_sup_products[: request.limit], start=1):
                f_ent = fused_by_id.get(prod.product_id)
                methods = list(f_ent.match_methods) if f_ent else []
                methods.insert(0, f"superlative_{active_superlative.kind}")
                fields = list(f_ent.matching_fields) if f_ent else []
                if active_superlative.kind in ("cheapest", "most_expensive"):
                    fields.append("price_inr")
                elif active_superlative.kind == "highest_rated":
                    fields.append("rating")
                elif active_superlative.kind == "highest_discount":
                    fields.append("discount_inr")
                elif active_superlative.attribute_key:
                    fields.append(active_superlative.attribute_key)
                c_val = self._constraint_evaluator.verify_product(prod, active_constraints)
                if not c_val.passed:
                    continue
                ranked_candidates.append(
                    ProductCandidate(
                        product_id=prod.product_id,
                        product=prod,
                        rank=len(ranked_candidates) + 1,
                        match_methods=list(dict.fromkeys(methods)),
                        matching_fields=list(dict.fromkeys(fields)),
                        constraint_validation=c_val,
                        diagnostics=f_ent.breakdown if f_ent else CandidateSignalBreakdown(),
                    )
                )
            ambiguity = compute_ambiguity_summary(ordered_sup_products)
            eligible_count = len(ordered_sup_products)
            eligible_out_ids = [p.product_id for p in ordered_sup_products] if request.include_all_eligible_ids else []
        else:
            # Standard ranked retrieval preserving all ambiguous variants
            ids_to_hydrate: list[str] = [e.item_id for e in fused_entries[: max(request.limit * 2, 30)]]
            # Also hydrate eligible set up to 250 items when constrained so AmbiguitySummary reflects ALL matching variants
            ambiguity_sample_ids = eligible_list if (eligible_set is not None and len(eligible_list) <= 250) else [e.item_id for e in fused_entries[:50]]
            all_needed = list(dict.fromkeys(ids_to_hydrate + ambiguity_sample_ids))
            hydrated = self._hydrate_products_by_ids(all_needed)

            ranked_candidates = self._build_product_candidates(
                fused_entries=fused_entries,
                fallback_ids=eligible_list if (eligible_set is not None and active_constraints.has_hard_constraints) else [],
                hydrated=hydrated,
                constraints=active_constraints,
                limit=request.limit,
            )

            ambiguity_products = [hydrated[pid] for pid in ambiguity_sample_ids if pid in hydrated]
            ambiguity = compute_ambiguity_summary(ambiguity_products)
            eligible_count = len(eligible_list) if eligible_set is not None else len(fused_entries)
            eligible_out_ids = (
                (eligible_list if eligible_set is not None else [e.item_id for e in fused_entries])
                if request.include_all_eligible_ids
                else []
            )

        fusion_ms = timer.mark("fusion")
        total_ms = timer.total_ms()

        diag = RetrievalDiagnostics(
            normalization_ms=norm_ms,
            entity_resolution_ms=ent_ms,
            constraint_filtering_ms=filter_ms,
            lexical_ms=lex_ms,
            fuzzy_ms=fz_ms,
            ngram_ms=ng_ms,
            query_embedding_ms=q_emb_ms,
            semantic_ms=sem_ms,
            fusion_ms=fusion_ms,
            total_latency_ms=total_ms,
            fts5_available=self._lexical_engine.fts5_available,
            semantic_available=self._semantic_engine.ensure_loaded(),
            embedding_model_id=self._semantic_engine.provider.info.model_id
            if self._semantic_engine.provider.is_available
            else None,
            warnings=list(dict.fromkeys(warnings)),
        )

        return RetrievalResult(
            original_query=request.query,
            normalized_query=norm.normalized_query,
            decomposed_query=norm.decomposed_query,
            tokens=norm.all_tokens,
            resolved_entities=resolved_entities,
            applied_constraints=active_constraints,
            applied_superlative=active_superlative,
            requested_attribute_keys=requested_attr_keys,
            eligible_candidate_count=eligible_count,
            eligible_product_ids=eligible_out_ids,
            ranked_candidates=ranked_candidates,
            superlative_tie_product_ids=superlative_ties,
            comparison_targets=comparison_results,
            ambiguity=ambiguity,
            category_gate=cat_gate,
            retrieval_mode=effective_mode,
            latency_ms=total_ms,
            diagnostics=diag,
        )

    def _run_channels_and_fuse(
        self,
        *,
        norm: NormalizedQuery,
        resolved_entities: list[ResolvedEntity],
        mode: str,
        eligible_set: set[str] | None,
        pool_size: int,
        warnings: list[str],
    ) -> tuple[list[FusedCandidateEntry], float, float, float, float, float]:
        if eligible_set is not None and len(eligible_set) == 0:
            return [], 0.0, 0.0, 0.0, 0.0, 0.0

        sub_timer = StageTimer()

        # Channel A: Exact ID, Exact Title & Entity (Brand + Product Line) lookups
        exact_id_hits: list[str] = []
        exact_title_hits: list[str] = []
        entity_hits: list[tuple[str, list[str]]] = []

        if mode in ("exact_only", "hybrid", "hybrid_constrained"):
            for ent in resolved_entities:
                if ent.entity_type == "product_id":
                    exact_id_hits.append(ent.canonical_value)

            # Check exact normalized or compact title
            exact_title_hits.extend(self._lexicon.title_lower_to_ids.get(norm.unicode_clean.lower(), []))
            for pid in self._lexicon.title_compact_to_ids.get(norm.compact_query, []):
                if pid not in exact_title_hits:
                    exact_title_hits.append(pid)

            # Entity brand + product_line candidates
            line_ents = [e for e in resolved_entities if e.entity_type == "product_line"]
            brand_ents = [e for e in resolved_entities if e.entity_type == "brand"]
            allowed_brands = {b for e in brand_ents for b in e.candidate_values}

            if line_ents:
                seen_epids: set[str] = set()
                for le in line_ents:
                    for cand_ln in le.candidate_values:
                        l_entry = self._lexicon.product_lines.get(cand_ln)
                        if not l_entry:
                            continue
                        for pid in l_entry.product_ids:
                            if pid in seen_epids:
                                continue
                            if eligible_set is not None and pid not in eligible_set:
                                continue
                            seen_epids.add(pid)
                            flds = ["product_line"] + (["brand"] if allowed_brands else [])
                            entity_hits.append((pid, flds))

        _ = sub_timer.mark("exact")

        # Channel B: SQLite FTS5 BM25
        fts5_tuples: list[tuple[str, float, list[str]]] = []
        if mode in ("lexical_fts5", "hybrid", "hybrid_constrained"):
            l_hits = self._lexical_engine.search_products(
                norm,
                limit=pool_size,
                eligible_ids=eligible_set,
            )
            fts5_tuples = [(h.item_id, h.bm25_score, h.matched_fields) for h in l_hits]
        lex_ms = sub_timer.mark("lexical")

        # Channel C: RapidFuzz
        fuzzy_tuples: list[tuple[str, float, list[str]]] = []
        if mode in ("fuzzy_rapidfuzz", "hybrid", "hybrid_constrained"):
            f_hits = self._fuzzy_engine.search_rapidfuzz(
                norm,
                limit=pool_size,
                eligible_ids=eligible_set,
            )
            fuzzy_tuples = [(h.product_id, h.score, h.matched_fields) for h in f_hits]
        fz_ms = sub_timer.mark("fuzzy")

        # Channel D: Character 3-grams
        ngram_tuples: list[tuple[str, float, list[str]]] = []
        if mode in ("char_ngram", "hybrid", "hybrid_constrained"):
            ng_hits = self._fuzzy_engine.search_char_ngrams(
                norm,
                limit=pool_size,
                eligible_ids=eligible_set,
            )
            ngram_tuples = [(h.product_id, h.score, h.matched_fields) for h in ng_hits]
        ng_ms = sub_timer.mark("ngram")

        # Channel E: FAISS Semantic Similarity
        sem_tuples: list[tuple[str, float]] = []
        q_emb_ms = 0.0
        sem_ms = 0.0
        if mode in ("semantic_faiss", "hybrid", "hybrid_constrained"):
            sem_query_str = norm.decomposed_query or norm.normalized_query
            sem_outcome = self._semantic_engine.search_products(
                sem_query_str,
                limit=pool_size,
                eligible_ids=eligible_set,
            )
            q_emb_ms = sem_outcome.query_embedding_ms
            sem_ms = sem_outcome.vector_search_ms
            if sem_outcome.warning:
                warnings.append(sem_outcome.warning)
            sem_tuples = [(h.item_id, h.cosine_score) for h in sem_outcome.hits]
            _ = sub_timer.mark("semantic")

        fused = self._fuser.fuse(
            exact_id_hits=exact_id_hits,
            exact_title_hits=exact_title_hits,
            entity_hits=entity_hits,
            fts5_hits=fts5_tuples,
            fuzzy_hits=fuzzy_tuples,
            ngram_hits=ngram_tuples,
            semantic_hits=sem_tuples,
            eligible_ids=eligible_set,
        )
        return fused, lex_ms, fz_ms, ng_ms, q_emb_ms, sem_ms

    def _build_product_candidates(
        self,
        *,
        fused_entries: list[FusedCandidateEntry],
        fallback_ids: list[str],
        hydrated: dict[str, ProductOut],
        constraints: ProductConstraints,
        limit: int,
    ) -> list[ProductCandidate]:
        candidates: list[ProductCandidate] = []
        seen: set[str] = set()

        for entry in fused_entries:
            if len(candidates) >= limit:
                break
            prod = hydrated.get(entry.item_id)
            if prod is None:
                prod = self._product_repo.get_by_id(entry.item_id)
            if prod is None:
                continue

            c_val: ConstraintValidationResult = self._constraint_evaluator.verify_product(prod, constraints)
            if not c_val.passed:
                continue

            seen.add(prod.product_id)
            candidates.append(
                ProductCandidate(
                    product_id=prod.product_id,
                    product=prod,
                    rank=len(candidates) + 1,
                    match_methods=entry.match_methods,
                    matching_fields=entry.matching_fields,
                    constraint_validation=c_val,
                    diagnostics=entry.breakdown,
                )
            )

        # If hard SQL constraints matched products that had zero lexical tokens left (e.g. pure structured filter query),
        # populate remaining slots deterministically from fallback_ids sorted by product_id.
        if len(candidates) < limit and fallback_ids:
            missing_to_load = [pid for pid in fallback_ids if pid not in seen][: (limit - len(candidates))]
            extra_hydrated = self._hydrate_products_by_ids(missing_to_load)
            for pid in missing_to_load:
                prod = extra_hydrated.get(pid)
                if prod is None:
                    continue
                c_val = self._constraint_evaluator.verify_product(prod, constraints)
                if not c_val.passed:
                    continue
                seen.add(pid)
                candidates.append(
                    ProductCandidate(
                        product_id=pid,
                        product=prod,
                        rank=len(candidates) + 1,
                        match_methods=["structured_sql_filter"],
                        matching_fields=["constraints"],
                        constraint_validation=c_val,
                        diagnostics=CandidateSignalBreakdown(),
                    )
                )

        return candidates

    @staticmethod
    def _rank_by_superlative(
        *,
        products: list[ProductOut],
        spec: SuperlativeSpec,
    ) -> tuple[list[ProductOut], list[str]]:
        """Sort the COMPLETE eligible set deterministically by authoritative structured values and capture ties."""
        if not products:
            return [], []

        if spec.kind == "cheapest":
            ordered = sorted(products, key=lambda p: (p.price_inr, p.product_id))
            best_val = ordered[0].price_inr
            ties = [p.product_id for p in ordered if p.price_inr == best_val]
            return ordered, ties

        if spec.kind == "most_expensive":
            ordered = sorted(products, key=lambda p: (-p.price_inr, p.product_id))
            best_val = ordered[0].price_inr
            ties = [p.product_id for p in ordered if p.price_inr == best_val]
            return ordered, ties

        if spec.kind == "highest_rated":
            # Exclude unrated (rating is None) — never invent a 0-star rating!
            rated = [p for p in products if p.rating is not None]
            if not rated:
                return [], []
            ordered = sorted(rated, key=lambda p: (-(p.rating or 0.0), -p.review_count, p.product_id))
            best_r = ordered[0].rating
            ties = [p.product_id for p in ordered if p.rating == best_r]
            return ordered, ties

        if spec.kind == "highest_discount":
            ordered = sorted(products, key=lambda p: (-p.discount_inr, p.price_inr, p.product_id))
            best_d = ordered[0].discount_inr
            ties = [p.product_id for p in ordered if p.discount_inr == best_d]
            return ordered, ties

        if spec.kind in ("largest_attribute", "smallest_attribute") and spec.attribute_key:
            key = spec.attribute_key
            with_num = [
                p
                for p in products
                if key in p.attributes
                and isinstance(p.attributes[key], (int, float))
                and not isinstance(p.attributes[key], bool)
            ]
            if not with_num:
                return [], []
            reverse_mult = -1.0 if spec.kind == "largest_attribute" else 1.0
            ordered = sorted(with_num, key=lambda p: (reverse_mult * float(p.attributes[key]), p.product_id))
            best_attr = float(ordered[0].attributes[key])
            ties = [p.product_id for p in ordered if abs(float(p.attributes[key]) - best_attr) <= 1e-9]
            return ordered, ties

        return products, []
