"""ComparisonParser extracting independent target plans and explicit vs missing comparison criteria."""

from __future__ import annotations

import re

from app.intelligence.contracts import (
    ComparisonSpec,
    ComparisonTargetPlan,
    ParsedNumericExpression,
    PreviousConversationState,
)
from app.intelligence.expression_lexicon import EXPRESSION_GROUPS
from app.retrieval.contracts import (
    AttributeConstraint,
    ProductConstraints,
    ResolvedEntity,
)
from app.retrieval.lexicon import CatalogueLexicon

_EXPLICIT_VS_CONNECTOR_RE = re.compile(r"\b(?:vs\.?|versus|compared\s+to|compared\s+with)\b", re.IGNORECASE)
_DISJUNCTIVE_CONNECTOR_RE = re.compile(r"\b(?:or|ya|aur|and)\b", re.IGNORECASE)

# Subjective 'better' without an explicit criterion ("which is better", "which one should I choose/buy", "kaunsa accha hai")
_SUBJECTIVE_BETTER_RE = re.compile(
    r"\b(?:which\s+(?:one\s+)?is\s+better|which\s+(?:one\s+)?should\s+i\s+(?:buy|choose|pick|get|go\s+with)|"
    r"kauns[ai]\s+(?:better|behtar|bhetar|acch[ai]|ach[ai]|badhiya|sahi)\s*(?:hai|rahega|hoga)?|kauns[ai]\s+lena\s+chahiye)\b",
    re.IGNORECASE,
)

_CRITERION_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\b(?:cheaper|costlier|more\s+expensive|costs?\s+(?:less|more)|price|cost|rate|daam|sast[aei]|meh(?:e)?ng[aei])\b", re.IGNORECASE), ("price_inr",)),
    (re.compile(r"\b(?:discount|off|chhoot)\b", re.IGNORECASE), ("discount_inr",)),
    (re.compile(r"\b(?:stock|available|availability)\b", re.IGNORECASE), ("stock_status",)),
    (re.compile(r"\b(?:rating|rated|reviews?)\b", re.IGNORECASE), ("rating",)),
    (re.compile(r"\b(?:lighter|heavier|weighs?(?:\s+(?:less|more))?|weight|halk[aei]|bha?ari|wazan)\b", re.IGNORECASE), ("weight_g", "weight_kg")),
    (re.compile(r"\b(?:bigger|smaller|capacity|volume|bad[aei]|chot[aei])\b", re.IGNORECASE), ("capacity_l", "capacity_ml", "volume_ml", "capacity_mah")),
    (re.compile(r"\b(?:thicker|thinner|thickness|mot[aei]|patl[aei])\b", re.IGNORECASE), ("thickness_mm",)),
    (re.compile(r"\b(?:warranty)\b", re.IGNORECASE), ("warranty_months",)),
    (re.compile(r"\b(?:battery|backup|runtime)\b", re.IGNORECASE), ("battery_life_hours", "runtime_min", "capacity_mah")),
    (re.compile(r"\b(?:watt|wattage|power)\b", re.IGNORECASE), ("output_w", "wattage_w")),
)


class ComparisonParser:
    """Builds separated comparison target plans without merging targets into impossible AND filters."""

    def __init__(self, lexicon: CatalogueLexicon) -> None:
        self._lex = lexicon

    def parse(
        self,
        *,
        normalized_query: str,
        resolved_entities: list[ResolvedEntity],
        base_constraints: ProductConstraints,
        numeric_expressions: list[ParsedNumericExpression],
        previous_state: PreviousConversationState | None = None,
    ) -> ComparisonSpec | None:
        if not normalized_query:
            return None

        has_vs = bool(_EXPLICIT_VS_CONNECTOR_RE.search(normalized_query))
        has_comp_cue = EXPRESSION_GROUPS["comparison_cue"].has_match(normalized_query) or has_vs
        has_disj = bool(_DISJUNCTIVE_CONNECTOR_RE.search(normalized_query))

        skus = [e for e in resolved_entities if e.entity_type == "product_id"]
        lines = [e for e in resolved_entities if e.entity_type == "product_line"]
        brands = [e for e in resolved_entities if e.entity_type == "brand"]
        colours = [e for e in resolved_entities if e.entity_type == "colour"]
        materials = [e for e in resolved_entities if e.entity_type == "material"]

        # Detect unit/pack variant comparisons (e.g. "50 ml vs 150 ml", "set of 3 ya set of 12")
        same_field_nums: dict[str, list[ParsedNumericExpression]] = {}
        for ne in numeric_expressions:
            if ne.mapped_field and ne.mapped_field != "price_inr" and ne.mapped_field != "product_line":
                same_field_nums.setdefault(ne.mapped_field, []).append(ne)
        multi_num_fields = {k: v for k, v in same_field_nums.items() if len({x.value for x in v}) >= 2}

        # Context comparison ("compare both of them", "in dono me kaunsa sasta hai", or "Which is cheaper?" right after a 2-item comparison)
        has_two_prior = (
            previous_state is not None
            and len(previous_state.candidate_product_ids or previous_state.active_product_ids) == 2
        )
        is_context_dual = has_comp_cue and (
            bool(re.search(r"\b(?:both|these\s+two|dono|between\s+them)\b", normalized_query))
            or (has_two_prior and len(skus) < 2 and len(lines) < 2 and len(brands) < 2)
        )

        # Distinguish genuine comparison from disjunctive browse ("show black or blue backpacks")
        is_actual_comparison = False
        if has_vs:
            is_actual_comparison = True
        elif has_comp_cue and (
            len(skus) >= 2
            or len(lines) >= 2
            or len(brands) >= 2
            or (len(colours) >= 2 and has_disj)
            or (len(materials) >= 2 and has_disj)
            or bool(multi_num_fields)
            or is_context_dual
        ):
            is_actual_comparison = True

        if not is_actual_comparison:
            return None

        # Extract comparison criteria
        criteria: list[str] = []
        for rx, flds in _CRITERION_PATTERNS:
            if rx.search(normalized_query):
                for f in flds:
                    if f not in criteria:
                        criteria.append(f)

        has_vague_better = bool(_SUBJECTIVE_BETTER_RE.search(normalized_query))
        criterion_missing = (len(criteria) == 0) and (
            has_vague_better or not any(w in normalized_query for w in ("difference", "farak", "antar", "compare"))
        )
        if has_vague_better and len(criteria) == 0:
            criterion_missing = True

        targets: list[ComparisonTargetPlan] = []
        comp_type: str = "general"

        # Build independent target branches in priority order: SKUs -> Product Lines -> Brands -> Colours -> Numeric Variants -> Context
        if len(skus) >= 2:
            comp_type = "model_or_line"
            for sku_ent in skus[:4]:
                tc = ProductConstraints(exact_product_id=sku_ent.canonical_value)
                targets.append(
                    ComparisonTargetPlan(
                        label=sku_ent.canonical_value,
                        resolved_entities=[sku_ent],
                        constraints=tc,
                        source_span=sku_ent.matched_span,
                    )
                )
        elif len(lines) >= 2:
            comp_type = "model_or_line"
            for ln_ent in lines[:4]:
                tc = base_constraints.model_copy(deep=True)
                tc.product_line = ln_ent.canonical_value
                if ln_ent.parent_brand:
                    tc.brand = ln_ent.parent_brand
                targets.append(
                    ComparisonTargetPlan(
                        label=ln_ent.canonical_value,
                        resolved_entities=[ln_ent],
                        constraints=tc,
                        source_span=ln_ent.matched_span,
                    )
                )
        elif len(brands) >= 2:
            comp_type = "brand"
            for br_ent in brands[:4]:
                tc = base_constraints.model_copy(deep=True)
                tc.brand = br_ent.canonical_value
                tc.product_line = None
                targets.append(
                    ComparisonTargetPlan(
                        label=br_ent.canonical_value,
                        resolved_entities=[br_ent],
                        constraints=tc,
                        source_span=br_ent.matched_span,
                    )
                )
        elif len(colours) >= 2:
            comp_type = "colour"
            seen_cols: set[str] = set()
            for col_ent in colours:
                if col_ent.canonical_value in seen_cols:
                    continue
                seen_cols.add(col_ent.canonical_value)
                tc = base_constraints.model_copy(deep=True)
                tc.attribute_constraints = [
                    ac for ac in tc.attribute_constraints if ac.key != "colour"
                ] + [
                    AttributeConstraint(
                        key="colour",
                        op="eq",
                        value=col_ent.canonical_value,
                        source_span=col_ent.matched_span,
                    )
                ]
                targets.append(
                    ComparisonTargetPlan(
                        label=f"colour={col_ent.canonical_value}",
                        resolved_entities=[col_ent],
                        constraints=tc,
                        source_span=col_ent.matched_span,
                    )
                )
        elif len(materials) >= 2:
            comp_type = "general"
            seen_mats: set[str] = set()
            for mat_ent in materials:
                if mat_ent.canonical_value in seen_mats:
                    continue
                seen_mats.add(mat_ent.canonical_value)
                tc = base_constraints.model_copy(deep=True)
                tc.attribute_constraints = [
                    ac for ac in tc.attribute_constraints if ac.key != "material"
                ] + [
                    AttributeConstraint(
                        key="material",
                        op="eq",
                        value=mat_ent.canonical_value,
                        source_span=mat_ent.matched_span,
                    )
                ]
                targets.append(
                    ComparisonTargetPlan(
                        label=f"material={mat_ent.canonical_value}",
                        resolved_entities=[mat_ent],
                        constraints=tc,
                        source_span=mat_ent.matched_span,
                    )
                )
        elif multi_num_fields:
            comp_type = "variant_size_or_pack"
            m_field, num_list = next(iter(multi_num_fields.items()))
            for ne in num_list[:4]:
                eff_v = ne.converted_value if ne.converted_value is not None else ne.value
                tc = base_constraints.model_copy(deep=True)
                tc.attribute_constraints = [
                    ac for ac in tc.attribute_constraints if ac.key != m_field
                ] + [
                    AttributeConstraint(
                        key=m_field,
                        op="eq",
                        value=eff_v,
                        source_span=ne.raw_span,
                    )
                ]
                targets.append(
                    ComparisonTargetPlan(
                        label=f"{m_field}={eff_v}",
                        resolved_entities=[],
                        constraints=tc,
                        source_span=ne.raw_span,
                    )
                )
        elif is_context_dual and previous_state is not None:
            comp_type = "context_follow_up"
            pool_ids = previous_state.candidate_product_ids or previous_state.active_product_ids
            for pid in pool_ids[:2]:
                targets.append(
                    ComparisonTargetPlan(
                        label=pid,
                        resolved_entities=[],
                        constraints=ProductConstraints(exact_product_id=pid),
                        source_span="context_dual",
                    )
                )

        if len(targets) < 2 and not is_context_dual:
            return None

        return ComparisonSpec(
            comparison_type=comp_type,  # type: ignore[arg-type]
            criterion_fields=criteria,
            criterion_missing=criterion_missing,
            targets=targets,
        )
