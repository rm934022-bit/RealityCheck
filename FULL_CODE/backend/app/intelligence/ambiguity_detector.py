"""AmbiguityDetector separating identity ambiguity from factual disagreement and linguistic uncertainty."""

from __future__ import annotations

from typing import Any

from app.intelligence.contracts import (
    AmbiguitySignal,
    ComparisonSpec,
    ContextReference,
    ExclusionConstraint,
    ParsedNumericExpression,
    PolicyTopicMatch,
    RequestedFact,
    VariantFactAgreement,
)
from app.retrieval.contracts import CategoryGateSignal, ProductConstraints, ResolvedEntity
from app.schemas.api import ProductOut


def _extract_product_fact_value(product: ProductOut, field_name: str) -> tuple[bool, Any]:
    """Return (is_present, value) from authoritative ProductOut top-level columns or attributes."""
    top_map = {
        "price_inr": product.price_inr,
        "mrp_inr": product.mrp_inr,
        "discount_inr": product.discount_inr,
        "stock_status": product.stock_status.value,
        "rating": product.rating,
        "review_count": product.review_count,
        "brand": product.brand,
        "category": product.category,
        "sub_category": product.sub_category,
        "title": product.title,
    }
    if field_name in top_map:
        val = top_map[field_name]
        return (val is not None), val
    if field_name in product.attributes:
        val = product.attributes[field_name]
        return (val is not None), val
    return False, None


class AmbiguityDetector:
    """Produces machine-readable AmbiguitySignals during parsing and post-retrieval analysis."""

    def detect_pre_retrieval(
        self,
        *,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        requested_facts: list[RequestedFact],
        hard_constraints: ProductConstraints,
        exclusions: list[ExclusionConstraint],
        numeric_expressions: list[ParsedNumericExpression],
        comparison: ComparisonSpec | None,
        policy_topics: list[PolicyTopicMatch],
        context_references: list[ContextReference],
        uncertain_negation_spans: list[str],
        unmapped_superlative_cue: str | None,
    ) -> list[AmbiguitySignal]:
        signals: list[AmbiguitySignal] = []

        # 1. Contradictory price or attribute constraints
        if (
            hard_constraints.min_price_inr is not None
            and hard_constraints.max_price_inr is not None
        ):
            if hard_constraints.min_price_inr > hard_constraints.max_price_inr or (
                hard_constraints.min_price_inr == hard_constraints.max_price_inr
                and (not hard_constraints.min_price_inclusive or not hard_constraints.max_price_inclusive)
            ):
                signals.append(
                    AmbiguitySignal(
                        code="CONTRADICTORY_PRICE_BOUNDS",
                        ambiguity_class="constraint",
                        description=(
                            f"Price minimum ({hard_constraints.min_price_inr}) conflicts with "
                            f"price maximum ({hard_constraints.max_price_inr})."
                        ),
                        affected_fields=["price_inr"],
                    )
                )

        # Requiring and excluding the exact same value
        excl_set = {(ex.field, str(ex.excluded_value).lower()) for ex in exclusions}
        if hard_constraints.brand and ("brand", hard_constraints.brand.lower()) in excl_set:
            signals.append(
                AmbiguitySignal(
                    code="CONTRADICTORY_CONSTRAINTS",
                    ambiguity_class="constraint",
                    description=f"Brand {hard_constraints.brand!r} is simultaneously required and excluded.",
                    affected_fields=["brand"],
                )
            )
        for ac in hard_constraints.attribute_constraints:
            if (ac.key, str(ac.value).lower()) in excl_set:
                signals.append(
                    AmbiguitySignal(
                        code="CONTRADICTORY_CONSTRAINTS",
                        ambiguity_class="constraint",
                        description=f"Attribute {ac.key}={ac.value!r} is simultaneously required and excluded.",
                        affected_fields=[ac.key],
                    )
                )

        # 2. Unresolved conversational pronouns / ordinal references
        unresolved_refs = [r for r in context_references if r.is_unresolved]
        if unresolved_refs:
            signals.append(
                AmbiguitySignal(
                    code="UNRESOLVED_CONTEXT_REFERENCE",
                    ambiguity_class="context",
                    description=(
                        f"Context expression(s) {[r.matched_span for r in unresolved_refs]} "
                        "cannot be resolved without prior conversation candidates."
                    ),
                    affected_fields=["context_references"],
                )
            )

        # 3. Missing comparison criterion ("which is better" without measurable dimension)
        if comparison is not None and comparison.criterion_missing:
            signals.append(
                AmbiguitySignal(
                    code="MISSING_COMPARISON_CRITERION",
                    ambiguity_class="criterion",
                    description="Comparison asks which product is better without specifying price, weight, rating, or another verifiable attribute.",
                    affected_fields=["comparison"],
                )
            )

        # 4. Multiple matching brands or product lines during entity resolution
        for ent in resolved_entities:
            if ent.is_ambiguous and ent.entity_type in ("brand", "product_line"):
                signals.append(
                    AmbiguitySignal(
                        code=f"AMBIGUOUS_{ent.entity_type.upper()}",
                        ambiguity_class="identity",
                        description=(
                            f"Span {ent.matched_span!r} matches multiple {ent.entity_type} identities "
                            f"or spans multiple brands ({ent.candidate_values})."
                        ),
                        affected_fields=[ent.entity_type],
                    )
                )

        # 5. Broad product type matching multiple subcategories (e.g. generic 'shoes' or 'chappal')
        if category_gate.status == "ambiguous_type":
            signals.append(
                AmbiguitySignal(
                    code="AMBIGUOUS_PRODUCT_SUBCATEGORY",
                    ambiguity_class="identity",
                    description=f"Product noun spans multiple subcategories: {category_gate.matched_sub_categories}.",
                    affected_fields=["sub_category"],
                )
            )

        # 6. Unclear attribute mapping or unresolvable superlative dimension
        for rf in requested_facts:
            if rf.alternative_fields and not category_gate.matched_sub_categories and rf.field not in ("discount_inr", "rating"):
                signals.append(
                    AmbiguitySignal(
                        code="UNCLEAR_ATTRIBUTE_MAPPING",
                        ambiguity_class="linguistic",
                        description=f"Requested attribute {rf.source_span!r} maps to multiple candidate keys {[rf.field] + rf.alternative_fields}.",
                        affected_fields=[rf.field] + rf.alternative_fields,
                    )
                )

        if unmapped_superlative_cue:
            signals.append(
                AmbiguitySignal(
                    code="UNSUPPORTED_SUPERLATIVE_DIMENSION",
                    ambiguity_class="criterion",
                    description=f"Superlative {unmapped_superlative_cue!r} has no verifiable numeric attribute in the target category.",
                    affected_fields=["superlative"],
                )
            )

        # 7. Uncertain numerical boundary or negation scope
        uncertain_nums = [n for n in numeric_expressions if n.boundary_uncertain]
        if uncertain_nums:
            signals.append(
                AmbiguitySignal(
                    code="UNCLEAR_NUMERIC_BOUNDARY",
                    ambiguity_class="linguistic",
                    description=f"Colloquial budget expression {[n.raw_span for n in uncertain_nums]} has inclusive/strict boundary ambiguity if items sit exactly on the limit.",
                    affected_fields=["price_inr"],
                )
            )

        if uncertain_negation_spans:
            signals.append(
                AmbiguitySignal(
                    code="UNCLEAR_NEGATION_SCOPE",
                    ambiguity_class="linguistic",
                    description=f"Negation scope uncertain for span(s): {uncertain_negation_spans}.",
                    affected_fields=["exclusions"],
                )
            )

        # 8. Multiple distinct policy topics
        distinct_parent_secs = {sid.split(".")[0] for pt in policy_topics for sid in pt.section_ids}
        if len(distinct_parent_secs) >= 2:
            signals.append(
                AmbiguitySignal(
                    code="MULTIPLE_POLICY_TOPICS",
                    ambiguity_class="policy",
                    description=f"Query spans multiple policy chapters: {[pt.topic_id for pt in policy_topics]}.",
                    affected_fields=["policy_topics"],
                )
            )

        return signals

    @staticmethod
    def evaluate_variant_fact_agreement(
        products: list[ProductOut],
        requested_facts: list[RequestedFact],
    ) -> tuple[list[VariantFactAgreement], list[AmbiguitySignal]]:
        """Distinguish identity variant multiplicity from actual factual disagreement across variants."""
        if not products:
            return [], []

        fields_to_check = [rf.field for rf in requested_facts] or ["price_inr", "stock_status"]
        agreements: list[VariantFactAgreement] = []
        extra_signals: list[AmbiguitySignal] = []

        for fld in dict.fromkeys(fields_to_check):
            observed: list[Any] = []
            missing = 0
            for prod in products:
                present, val = _extract_product_fact_value(prod, fld)
                if not present:
                    missing += 1
                elif val not in observed:
                    observed.append(val)

            # All variants agree only if at most 1 distinct value exists AND not a mix of present vs missing
            mix_present_missing = (missing > 0 and len(observed) > 0)
            agrees = (len(observed) <= 1) and not mix_present_missing
            agreements.append(
                VariantFactAgreement(
                    field=fld,
                    distinct_values=observed,
                    missing_count=missing,
                    all_variants_agree=agrees,
                )
            )

        if len(products) > 1:
            disagreeing_fields = [a.field for a in agreements if not a.all_variants_agree]
            if disagreeing_fields:
                extra_signals.append(
                    AmbiguitySignal(
                        code="FACTUAL_VARIANT_DISAGREEMENT",
                        ambiguity_class="factual",
                        description=(
                            f"{len(products)} matching variants disagree on requested fact(s): {disagreeing_fields}."
                        ),
                        affected_fields=disagreeing_fields,
                    )
                )
            else:
                extra_signals.append(
                    AmbiguitySignal(
                        code="IDENTITY_VARIANT_MULTIPLICITY_FACT_AGREEMENT",
                        ambiguity_class="identity",
                        description=(
                            f"{len(products)} variants match, but all variants share identical values for requested fact(s)."
                        ),
                        affected_fields=[a.field for a in agreements],
                    )
                )

        return agreements, extra_signals
