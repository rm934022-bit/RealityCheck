"""QueryPlanValidator verifying catalogue field names, types, operators, ranges, and contradictions."""

from __future__ import annotations

from app.intelligence.attribute_registry import AttributeRegistry
from app.intelligence.contracts import PlanValidationReport, QueryIntent, QueryPlan
from app.intelligence.policy_topic_registry import PolicyTopicRegistry
from app.retrieval.lexicon import CatalogueLexicon

_ALLOWED_OPERATORS: frozenset[str] = frozenset(
    {"eq", "gt", "gte", "lt", "lte", "contains", "exists", "missing"}
)


class QueryPlanValidator:
    """Validates a QueryPlan before any repository or retrieval execution."""

    def __init__(
        self,
        *,
        lexicon: CatalogueLexicon,
        attribute_registry: AttributeRegistry,
        policy_registry: PolicyTopicRegistry,
    ) -> None:
        self._lex = lexicon
        self._attr_reg = attribute_registry
        self._pol_reg = policy_registry
        self._valid_policy_sections = set(policy_registry.all_covered_subsections()) | {
            str(i) for i in range(1, 9)
        }

    def validate(self, plan: QueryPlan) -> PlanValidationReport:
        errors: list[str] = []
        warnings: list[str] = []
        contradictions: list[str] = []

        hc = plan.hard_constraints

        # 1. Entity & taxonomy reference checks
        if hc.exact_product_id is not None and hc.exact_product_id not in self._lex.product_ids:
            errors.append(f"exact_product_id {hc.exact_product_id!r} does not exist in official catalogue.")

        if hc.brand is not None and hc.brand not in self._lex.brands:
            errors.append(f"brand {hc.brand!r} is not one of the 51 official brands.")

        if hc.category is not None and hc.category not in self._lex.categories:
            errors.append(f"category {hc.category!r} is not one of the 10 official categories.")

        if hc.sub_category is not None and hc.sub_category not in self._lex.sub_categories:
            errors.append(f"sub_category {hc.sub_category!r} is not one of the 91 official sub-categories.")

        if hc.product_line is not None and hc.product_line not in self._lex.product_lines:
            warnings.append(f"product_line {hc.product_line!r} is not in canonical product_lines map.")

        # 2. Price & rating range consistency
        if hc.min_price_inr is not None and hc.max_price_inr is not None:
            if hc.min_price_inr > hc.max_price_inr:
                contradictions.append(
                    f"min_price_inr ({hc.min_price_inr}) exceeds max_price_inr ({hc.max_price_inr})."
                )
            elif hc.min_price_inr == hc.max_price_inr and (
                not hc.min_price_inclusive or not hc.max_price_inclusive
            ):
                contradictions.append(
                    f"Empty strict price interval at {hc.min_price_inr}."
                )

        if hc.min_rating is not None and hc.max_rating is not None and hc.min_rating > hc.max_rating:
            contradictions.append(
                f"min_rating ({hc.min_rating}) exceeds max_rating ({hc.max_rating})."
            )

        # 3. Requested facts field validity
        for rf in plan.requested_facts:
            if not self._attr_reg.is_valid_field(rf.field):
                errors.append(f"Invalid requested_facts field {rf.field!r}.")
            for af in rf.alternative_fields:
                if not self._attr_reg.is_valid_field(af):
                    errors.append(f"Invalid requested_facts alternative field {af!r}.")
            if rf.policy_exception_section is not None and rf.field != "warranty_months":
                errors.append(
                    f"Policy exception section {rf.policy_exception_section!r} is only permitted on warranty_months, not {rf.field!r}."
                )

        # 4. Structured attribute constraint keys, operators, and types
        for ac in hc.attribute_constraints:
            spec = self._attr_reg.get(ac.key)
            if spec is None:
                errors.append(f"Unknown attribute constraint key {ac.key!r}.")
                continue
            if ac.op not in _ALLOWED_OPERATORS:
                errors.append(f"Unsupported operator {ac.op!r} on {ac.key!r}.")
            elif ac.op not in spec.supported_operators:
                errors.append(
                    f"Operator {ac.op!r} is incompatible with attribute {ac.key!r} (types={spec.value_types})."
                )
            if ac.op in ("gt", "gte", "lt", "lte") and (
                isinstance(ac.value, bool) or not isinstance(ac.value, (int, float))
            ):
                errors.append(f"Numeric operator {ac.op!r} on {ac.key!r} requires numeric value, got {ac.value!r}.")

        # 5. Contradictions between hard constraints and exclusions
        excl_pairs = {(ex.field, str(ex.excluded_value).lower()) for ex in plan.exclusions}
        if hc.brand and ("brand", hc.brand.lower()) in excl_pairs:
            contradictions.append(f"Brand {hc.brand!r} is both required and excluded.")
        if hc.exact_product_id and ("product_id", hc.exact_product_id.lower()) in excl_pairs:
            contradictions.append(f"Product {hc.exact_product_id!r} is both required and excluded.")
        for ac in hc.attribute_constraints:
            if ac.op == "eq" and (ac.key, str(ac.value).lower()) in excl_pairs:
                contradictions.append(
                    f"Attribute {ac.key}={ac.value!r} is both required and excluded."
                )

        # Duplicate hard equality constraints with conflicting values on the same attribute key
        eq_by_key: dict[str, set[str]] = {}
        for ac in hc.attribute_constraints:
            if ac.op == "eq":
                eq_by_key.setdefault(ac.key, set()).add(str(ac.value).lower())
        for ak, vals in eq_by_key.items():
            if len(vals) > 1:
                contradictions.append(
                    f"Conflicting simultaneous equality constraints on {ak!r}: {sorted(vals)}."
                )

        # 6. Comparison target separation
        if plan.comparison is not None:
            if plan.comparison.comparison_type != "context_follow_up" and len(plan.comparison.targets) < 2:
                errors.append("ComparisonSpec requires at least 2 distinct targets.")
            labels = [t.label for t in plan.comparison.targets]
            if len(labels) != len(set(labels)):
                warnings.append(f"Duplicate comparison target labels detected: {labels}.")

        # 7. Superlative attribute validity
        if plan.superlative is not None and plan.superlative.attribute_key is not None:
            s_spec = self._attr_reg.get(plan.superlative.attribute_key)
            if s_spec is None:
                errors.append(f"Superlative references unknown attribute {plan.superlative.attribute_key!r}.")
            elif "int" not in s_spec.value_types and "float" not in s_spec.value_types:
                errors.append(
                    f"Superlative attribute {plan.superlative.attribute_key!r} is non-numeric ({s_spec.value_types})."
                )

        # 8. Policy topic and section validity
        for pt in plan.policy_topics:
            if self._pol_reg.get(pt.topic_id) is None:
                errors.append(f"Unknown policy topic_id {pt.topic_id!r}.")
            for sid in pt.section_ids:
                if sid not in self._valid_policy_sections:
                    errors.append(f"Unknown policy section_id {sid!r} in topic {pt.topic_id!r}.")

        # 9. Minimum evidence check for retrieval
        if not plan.normalized_query:
            warnings.append("Query is empty after normalization.")
        elif (
            plan.primary_intent == QueryIntent.UNKNOWN
            and not plan.resolved_entities
            and not hc.has_hard_constraints
            and not plan.policy_topics
        ):
            warnings.append("Query contains insufficient domain evidence for grounded retrieval.")

        is_valid = (len(errors) == 0) and (len(contradictions) == 0)
        return PlanValidationReport(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            contradictions=contradictions,
        )
