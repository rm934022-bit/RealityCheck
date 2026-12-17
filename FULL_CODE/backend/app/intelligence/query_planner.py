"""Deterministic QueryPlanner orchestrating Phase 3 bilingual understanding into a validated QueryPlan."""

from __future__ import annotations

import re
import time
from typing import Callable

from app.intelligence.ambiguity_detector import AmbiguityDetector
from app.intelligence.attribute_mapper import AttributeMapper
from app.intelligence.attribute_registry import AttributeRegistry
from app.intelligence.comparison_parser import ComparisonParser
from app.intelligence.context_reference_parser import ContextReferenceParser
from app.intelligence.contracts import (
    ConversationalIntent,
    ParsedNumericExpression,
    PreviousConversationState,
    QueryPlan,
    RequestedFact,
)
from app.intelligence.conversational_intent import (
    classify_conversational_intent,
    strip_leading_conversational_prefix,
)
from app.intelligence.expression_lexicon import (
    CONVERSATIONAL_ABBREVIATIONS,
    EXPRESSION_GROUPS,
    HINGLISH_LEXICAL_MARKERS,
    transliterate_devanagari_phrases,
)
from app.intelligence.intent_classifier import IntentClassifier, UnsupportedRequestDetector
from app.intelligence.language_detector import LanguageDetector
from app.intelligence.negation_parser import NegationParser
from app.intelligence.numeric_parser import NumericExpressionParser
from app.intelligence.plan_validator import QueryPlanValidator
from app.intelligence.policy_intent_parser import PolicyIntentParser
from app.intelligence.policy_topic_registry import PolicyTopicRegistry
from app.intelligence.preference_parser import PreferenceParser
from app.intelligence.superlative_parser import SuperlativeParser
from app.retrieval.category_gate import CategoryGate
from app.retrieval.contracts import PolicyRetrievalResult
from app.retrieval.entity_resolver import EntityResolver
from app.retrieval.lexicon import CatalogueLexicon
from app.retrieval.normalizer import CONVERSATIONAL_STOPWORDS, NEGATION_TOKENS, QueryNormalizer


def _expand_conversational_abbreviations(text: str) -> str:
    tokens = text.split()
    expanded: list[str] = []
    for tok in tokens:
        low = tok.lower().strip("?.!,")
        if low in CONVERSATIONAL_ABBREVIATIONS:
            suffix = tok[len(tok.rstrip("?.!,")) :]
            expanded.append(CONVERSATIONAL_ABBREVIATIONS[low] + suffix)
        else:
            expanded.append(tok)
    return " ".join(expanded)


class QueryPlanner:
    """Produces a validated structured QueryPlan reusing Phase 2 normalizer, lexicon, and entity resolver."""

    def __init__(
        self,
        *,
        lexicon: CatalogueLexicon,
        attribute_registry: AttributeRegistry,
        policy_registry: PolicyTopicRegistry | None = None,
        policy_search_fn: Callable[[str], PolicyRetrievalResult] | None = None,
    ) -> None:
        self._lexicon = lexicon
        self._attr_registry = attribute_registry
        self._pol_registry = policy_registry or PolicyTopicRegistry()

        self._lang_detector = LanguageDetector()
        self._normalizer = QueryNormalizer()
        self._entity_resolver = EntityResolver(self._lexicon)
        self._category_gate = CategoryGate(self._lexicon)
        self._numeric_parser = NumericExpressionParser(self._attr_registry)
        self._negation_parser = NegationParser(self._lexicon, self._attr_registry)
        self._preference_parser = PreferenceParser(self._lexicon)
        self._attribute_mapper = AttributeMapper(self._lexicon, self._attr_registry)
        self._comparison_parser = ComparisonParser(self._lexicon)
        self._superlative_parser = SuperlativeParser(self._attr_registry)
        self._policy_parser = PolicyIntentParser(self._pol_registry, policy_search_fn=policy_search_fn)
        self._context_parser = ContextReferenceParser()
        self._unsupported_detector = UnsupportedRequestDetector()
        self._intent_classifier = IntentClassifier()
        self._ambiguity_detector = AmbiguityDetector()
        self._validator = QueryPlanValidator(
            lexicon=self._lexicon,
            attribute_registry=self._attr_registry,
            policy_registry=self._pol_registry,
        )

    @property
    def attribute_registry(self) -> AttributeRegistry:
        return self._attr_registry

    @property
    def policy_registry(self) -> PolicyTopicRegistry:
        return self._pol_registry

    def plan(
        self,
        raw_query: str,
        *,
        previous_state: PreviousConversationState | None = None,
    ) -> QueryPlan:
        t0 = time.perf_counter()
        original = raw_query if isinstance(raw_query, str) else ""

        # 1. Language detection + leading social opener extraction + Devanagari phrase transliteration + normalization
        detected_lang, lang_markers = self._lang_detector.detect(original)
        prefix_outcome = strip_leading_conversational_prefix(original)
        parse_input = prefix_outcome.remainder_query if prefix_outcome.prefix_intent is not None else original
        translit_text, dev_hits = transliterate_devanagari_phrases(parse_input)
        for dh in dev_hits:
            if dh not in lang_markers:
                lang_markers.append(dh)
        pre_expanded = _expand_conversational_abbreviations(translit_text)
        norm = self._normalizer.normalize(pre_expanded)

        # 2. Entity resolution & CategoryGate (reusing Phase 2 modules directly)
        resolved_entities = self._entity_resolver.resolve(norm)
        cat_gate = self._category_gate.evaluate(norm, resolved_entities)

        active_sub = (
            cat_gate.matched_sub_categories[0]
            if len(cat_gate.matched_sub_categories) == 1
            else (previous_state.prior_sub_category if previous_state else None)
        )
        active_cat = (
            cat_gate.matched_categories[0]
            if len(cat_gate.matched_categories) == 1
            else (previous_state.prior_category if previous_state else None)
        )

        # 3. Policy topic & policy-gap analysis
        pol_outcome = self._policy_parser.parse(
            normalized_query=norm.normalized_query,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            previous_state=previous_state,
        )
        has_product_entity = any(
            e.entity_type in ("product_id", "brand", "product_line") for e in resolved_entities
        )
        is_policy_only = bool(pol_outcome.topics) and not has_product_entity

        # 4. Negations & exclusions
        neg_outcome = self._negation_parser.parse(original, norm.normalized_query)

        # 5. Numeric, unit, model-number, and budget expressions
        numeric_exprs = self._numeric_parser.parse(
            pre_expanded,
            resolved_entities=resolved_entities,
            category=active_cat,
            sub_category=active_sub,
        )

        # 6. Preliminary comparison cue check so PreferenceParser separates alternatives from comparisons
        preliminary_comp_cue = EXPRESSION_GROUPS["comparison_cue"].has_match(norm.normalized_query) or bool(
            re.search(r"\b(?:vs\.?|versus)\b", norm.normalized_query)
        )
        pref_outcome = self._preference_parser.parse(
            norm.normalized_query,
            is_comparison_query=preliminary_comp_cue,
        )

        # 7. Requested facts vs mandatory filtering constraints + Policy 3.1 warranty metadata
        attr_outcome = self._attribute_mapper.map_facts_and_constraints(
            normalized=norm,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            numeric_expressions=numeric_exprs,
            exclusions=neg_outcome.exclusions,
            soft_preferences=pref_outcome.soft_preferences,
            alternatives=pref_outcome.alternatives,
            is_comparison=preliminary_comp_cue,
            is_policy_only=is_policy_only,
        )

        # 8. Context reference detection & prior-state constraint inheritance
        has_refine_sigs = bool(
            attr_outcome.requested_facts
            or neg_outcome.exclusions
            or pref_outcome.soft_preferences
            or attr_outcome.hard_constraints.has_hard_constraints
            or preliminary_comp_cue
            or EXPRESSION_GROUPS["superlative_cue"].has_match(norm.normalized_query)
            or EXPRESSION_GROUPS["recommendation_cue"].has_match(norm.normalized_query)
        )
        ctx_outcome = self._context_parser.parse_and_merge(
            normalized_query=norm.normalized_query,
            current_constraints=attr_outcome.hard_constraints,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            previous_state=previous_state,
            has_policy_topic=bool(pol_outcome.topics),
            has_refinement_signals=has_refine_sigs,
        )
        effective_constraints = ctx_outcome.merged_constraints
        requested_facts = list(attr_outcome.requested_facts)
        for inh_f in ctx_outcome.inherited_requested_facts:
            if not any(f.field == inh_f for f in requested_facts):
                requested_facts.append(RequestedFact(field=inh_f, source_span="inherited_from_prior_turn"))

        # Check contradictory same-field dual equality (e.g. 'cotton and polyester t-shirts' or 'blue and red tee' without 'or'/'vs')
        if not preliminary_comp_cue and not pref_outcome.alternatives and re.search(r"\band\b", norm.normalized_query):
            from app.retrieval.contracts import AttributeConstraint

            col_ents = [e.canonical_value for e in resolved_entities if e.entity_type == "colour"]
            if len(set(col_ents)) >= 2:
                for extra_c in dict.fromkeys(col_ents):
                    if not any(ac.key == "colour" and ac.value == extra_c for ac in effective_constraints.attribute_constraints):
                        effective_constraints.attribute_constraints.append(
                            AttributeConstraint(key="colour", op="eq", value=extra_c, source_span=extra_c)
                        )
            mat_ents = [e.canonical_value for e in resolved_entities if e.entity_type == "material"]
            if len(set(mat_ents)) >= 2:
                for extra_m in dict.fromkeys(mat_ents):
                    if not any(ac.key == "material" and ac.value == extra_m for ac in effective_constraints.attribute_constraints):
                        effective_constraints.attribute_constraints.append(
                            AttributeConstraint(key="material", op="eq", value=extra_m, source_span=extra_m)
                        )

        # 9. Full comparison target plan & superlative parsing
        comparison_spec = self._comparison_parser.parse(
            normalized_query=norm.normalized_query,
            resolved_entities=resolved_entities,
            base_constraints=effective_constraints,
            numeric_expressions=numeric_exprs,
            previous_state=previous_state,
        )
        if comparison_spec is not None:
            for cf in comparison_spec.criterion_fields:
                if not any(rf.field == cf for rf in requested_facts):
                    requested_facts.append(RequestedFact(field=cf, source_span="comparison_criterion"))

        sup_outcome = self._superlative_parser.parse(
            norm.normalized_query,
            is_comparison=(comparison_spec is not None),
            category=effective_constraints.category or active_cat,
            sub_category=effective_constraints.sub_category or active_sub,
        )
        if sup_outcome.spec is not None:
            if sup_outcome.spec.kind in ("cheapest", "most_expensive") and not any(
                rf.field == "price_inr" for rf in requested_facts
            ):
                requested_facts.append(RequestedFact(field="price_inr", source_span="superlative_price"))
            elif sup_outcome.spec.kind == "highest_rated" and not any(
                rf.field == "rating" for rf in requested_facts
            ):
                requested_facts.append(RequestedFact(field="rating", source_span="superlative_rating"))
            elif sup_outcome.spec.kind == "highest_discount" and not any(
                rf.field == "discount_inr" for rf in requested_facts
            ):
                requested_facts.append(RequestedFact(field="discount_inr", source_span="superlative_discount"))
            elif sup_outcome.spec.attribute_key and not any(
                rf.field == sup_outcome.spec.attribute_key for rf in requested_facts
            ):
                requested_facts.append(
                    RequestedFact(field=sup_outcome.spec.attribute_key, source_span="superlative_attribute")
                )

        # 10. Unsupported request signals, multi-intent classification, unresolved spans, and ambiguity detection
        unsupported_signals = self._unsupported_detector.detect(
            normalized_query=norm.normalized_query,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            policy_gap_topics=pol_outcome.policy_gap_topics,
            policy_topics=pol_outcome.topics,
            original_query=original,
        )

        primary_intent, secondary_intents = self._intent_classifier.classify(
            normalized_query=norm.normalized_query,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            requested_facts=requested_facts,
            hard_constraints=effective_constraints,
            comparison=comparison_spec,
            superlative=sup_outcome.spec,
            policy_topics=pol_outcome.topics,
            context_references=ctx_outcome.references,
            unsupported_signals=unsupported_signals,
            previous_state=previous_state,
        )

        unresolved_entities, unresolved_spans = self._identify_unresolved_tokens(
            original_query=original,
            normalized_tokens=norm.content_tokens,
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            requested_facts=requested_facts,
            numeric_exprs=numeric_exprs,
        )

        ambiguity_signals = self._ambiguity_detector.detect_pre_retrieval(
            resolved_entities=resolved_entities,
            category_gate=cat_gate,
            requested_facts=requested_facts,
            hard_constraints=effective_constraints,
            exclusions=neg_outcome.exclusions,
            numeric_expressions=numeric_exprs,
            comparison=comparison_spec,
            policy_topics=pol_outcome.topics,
            context_references=ctx_outcome.references,
            uncertain_negation_spans=neg_outcome.uncertain_negation_spans,
            unmapped_superlative_cue=sup_outcome.unmapped_cue,
        )

        has_shop_or_pol_signals = bool(
            resolved_entities
            or cat_gate.matched_sub_categories
            or cat_gate.matched_categories
            or pol_outcome.topics
            or requested_facts
            or effective_constraints.has_hard_constraints
            or neg_outcome.exclusions
            or pref_outcome.soft_preferences
            or comparison_spec is not None
            or sup_outcome.spec is not None
        )
        conv_intent = classify_conversational_intent(
            original_query=original,
            normalized_query=norm.normalized_query,
            has_shopping_or_policy_signals=has_shop_or_pol_signals,
            has_unsupported_signals=bool(unsupported_signals),
            context_references=ctx_outcome.references,
            previous_state=previous_state,
        )
        leading_social = (
            prefix_outcome.prefix_intent
            if conv_intent in (ConversationalIntent.SHOPPING_QUERY, ConversationalIntent.CONTEXTUAL_FOLLOW_UP)
            and prefix_outcome.prefix_intent is not None
            else None
        )
        leading_span = prefix_outcome.prefix_span if leading_social is not None else None

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        draft_plan = QueryPlan(
            original_query=original,
            normalized_query=norm.normalized_query,
            decomposed_query=norm.decomposed_query,
            detected_language=detected_lang,
            language_markers=lang_markers,
            primary_intent=primary_intent,
            secondary_intents=secondary_intents,
            conversational_intent=conv_intent,
            leading_social_intent=leading_social,
            leading_social_span=leading_span,
            resolved_entities=resolved_entities,
            unresolved_entities=unresolved_entities,
            category_gate=cat_gate,
            requested_facts=requested_facts,
            numeric_expressions=numeric_exprs,
            hard_constraints=effective_constraints,
            soft_preferences=pref_outcome.soft_preferences,
            exclusions=neg_outcome.exclusions,
            alternative_constraint_groups=pref_outcome.alternatives,
            comparison=comparison_spec,
            superlative=sup_outcome.spec,
            policy_topics=pol_outcome.topics,
            warranty_interpretation=attr_outcome.warranty_interpretation,
            context_references=ctx_outcome.references,
            constraint_updates=ctx_outcome.updates,
            ambiguity_signals=ambiguity_signals,
            unsupported_signals=unsupported_signals,
            unresolved_spans=unresolved_spans,
            parsing_latency_ms=elapsed_ms,
        )

        validation_report = self._validator.validate(draft_plan)
        return draft_plan.model_copy(
            update={
                "validation": validation_report,
                "parsing_latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }
        )

    def _identify_unresolved_tokens(
        self,
        *,
        original_query: str,
        normalized_tokens: list[str],
        resolved_entities: list,
        category_gate,
        requested_facts: list[RequestedFact],
        numeric_exprs: list[ParsedNumericExpression],
    ) -> tuple[list[str], list[str]]:
        """Identify unrecognized proper-noun/entity tokens vs general unresolved spans."""
        accounted: set[str] = set(CONVERSATIONAL_STOPWORDS) | set(NEGATION_TOKENS) | set(HINGLISH_LEXICAL_MARKERS)
        accounted.update(
            {
                "price", "rate", "cost", "mrp", "discount", "stock", "available", "under", "below",
                "less", "than", "above", "over", "more", "between", "up", "at", "most", "least",
                "maximum", "minimum", "cheapest", "costliest", "expensive", "cheaper", "better",
                "compare", "vs", "versus", "difference", "only", "prefer", "preferably", "options",
                "recommend", "suggest", "return", "refund", "exchange", "warranty", "delivery",
                "shipping", "free", "cancel", "cancellation", "cod", "cash", "gst", "tax", "coupon",
                "match", "seal", "opened", "broken", "damaged", "defective", "claim", "order",
                "dispatched", "shipped", "before", "after", "this", "that", "one", "first", "second",
                "third", "both", "same", "brand", "highest", "lowest", "rated", "best", "top", "largest", "smallest", "biggest", "size", "sizes", "pack", "set", "pieces",
            }
        )
        for ent in resolved_entities:
            accounted.update(ent.matched_span.lower().split())
            accounted.update(ent.canonical_value.lower().split())
        for hn in category_gate.matched_head_nouns:
            accounted.update(hn.lower().split())
        for sub in category_gate.matched_sub_categories:
            accounted.update(sub.lower().split())
        for cat in category_gate.matched_categories:
            accounted.update(cat.lower().split())
        for rf in requested_facts:
            accounted.update(rf.source_span.lower().split())
            accounted.update(rf.field.lower().split("_"))
        for ne in numeric_exprs:
            accounted.update(re.findall(r"[a-z0-9.]+", ne.raw_span.lower()))

        # Capitalized words in original query that failed to resolve to any catalogue entity or category
        # A sentence-initial capital ("Highest rated ...", "Show ...") carries no proper-noun signal.
        cap_words = {
            m.group(0).lower(): m.group(0)
            for m in re.finditer(r"\b[A-Z][A-Za-z0-9]{2,}\b", original_query)
            if m.start() > len(original_query) - len(original_query.lstrip())
        }
        unresolved_ents: list[str] = []
        unresolved_spans: list[str] = []

        for tok in normalized_tokens:
            if tok in accounted or tok.isdigit() or len(tok) <= 2:
                continue
            if tok in cap_words and tok not in unresolved_ents:
                unresolved_ents.append(cap_words[tok])
            elif tok not in unresolved_spans:
                unresolved_spans.append(tok)

        return unresolved_ents, unresolved_spans
