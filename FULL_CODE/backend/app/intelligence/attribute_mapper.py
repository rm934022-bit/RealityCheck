"""AttributeMapper separating requested facts (questions) from mandatory selection constraints."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.intelligence.attribute_registry import AttributeRegistry
from app.intelligence.contracts import (
    AlternativeConstraintGroup,
    ExclusionConstraint,
    NumericRole,
    ParsedNumericExpression,
    RequestedFact,
    SoftPreference,
    WarrantyPolicyInterpretation,
)
from app.intelligence.expression_lexicon import EXPRESSION_GROUPS
from app.retrieval.contracts import (
    AttributeConstraint,
    CategoryGateSignal,
    ProductConstraints,
    ResolvedEntity,
)
from app.retrieval.lexicon import MATERIAL_ATTRIBUTE_KEYS, CatalogueLexicon
from app.retrieval.normalizer import NormalizedQuery

# Detects predicated value verification questions:
#   - "Is this shirt cotton?" / "Is SKU-123 waterproof?" / "Does this bag have a laptop compartment?"
#   - "... cotton hai?" / "... cotton hai kya?" / "... bluetooth hai?" / "... paraben free?"
_COPULA_PREFIX_Q_RE = re.compile(
    r"^\s*(?:is|are|does|do|can|will|kya)\s+",
    re.IGNORECASE,
)
_INTERROGATIVE_ATTR_VALUE_Q_RE = re.compile(
    r"\b(?:what|which|how\s+many|how\s+much|kitna|kitni|kitne|konsa|konsi|kaunsa|kaunsi|kya)\b",
    re.IGNORECASE,
)
_BED_SIZE_RE = re.compile(r"\b(king|queen|single|double)\b", re.IGNORECASE)
_GENDER_RE = re.compile(r"\b(men|women|boys|girls|kids(?!\s+wear)|unisex)\b", re.IGNORECASE)


@dataclass
class AttributeMappingOutcome:
    """Cleanly separated requested facts, hard ProductConstraints, and Policy 3.1 warranty metadata."""

    requested_facts: list[RequestedFact] = field(default_factory=list)
    hard_constraints: ProductConstraints = field(default_factory=ProductConstraints)
    warranty_interpretation: WarrantyPolicyInterpretation = field(
        default_factory=WarrantyPolicyInterpretation
    )
    unmapped_attribute_cues: list[str] = field(default_factory=list)


class AttributeMapper:
    """Maps query entities, bilingual attribute expressions, and numbers into RequestedFacts vs ProductConstraints."""

    def __init__(self, lexicon: CatalogueLexicon, registry: AttributeRegistry) -> None:
        self._lex = lexicon
        self._reg = registry

    def map_facts_and_constraints(
        self,
        *,
        normalized: NormalizedQuery,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        numeric_expressions: list[ParsedNumericExpression],
        exclusions: list[ExclusionConstraint],
        soft_preferences: list[SoftPreference],
        alternatives: list[AlternativeConstraintGroup],
        is_comparison: bool,
        is_policy_only: bool,
    ) -> AttributeMappingOutcome:
        q = normalized.normalized_query
        raw_q = normalized.original_query
        facts: list[RequestedFact] = []
        constraints = ProductConstraints()

        def _add_fact(
            fld: str,
            *,
            alts: list[str] | None = None,
            expected_val: object = None,
            is_verif: bool = False,
            span: str = "",
        ) -> None:
            if any(f.field == fld for f in facts):
                return
            merged_alts = list(alts or [])
            sibling_units: dict[str, tuple[str, ...]] = {
                "capacity_l": ("capacity_ml", "volume_ml", "capacity_mah"),
                "capacity_ml": ("capacity_l", "volume_ml"),
                "volume_ml": ("capacity_ml", "capacity_l"),
                "capacity_mah": ("capacity_l", "battery_life_hours"),
                "wattage_w": ("output_w",),
                "output_w": ("wattage_w",),
                "weight_g": ("weight_kg",),
                "weight_kg": ("weight_g",),
            }
            if expected_val is None:
                for sib in sibling_units.get(fld, ()):
                    if sib not in merged_alts:
                        merged_alts.append(sib)
            pol_exc = "3.1" if fld == "warranty_months" else None
            facts.append(
                RequestedFact(
                    field=fld,
                    alternative_fields=merged_alts,
                    expected_value_check=expected_val,
                    is_verification_question=is_verif,
                    policy_exception_section=pol_exc,
                    source_span=span,
                )
            )

        # Determine active category / sub_category context
        active_sub: str | None = (
            category_gate.matched_sub_categories[0]
            if category_gate.status == "recognized_category" and len(category_gate.matched_sub_categories) == 1
            else None
        )
        active_cat: str | None = (
            category_gate.matched_categories[0]
            if len(category_gate.matched_categories) == 1
            else None
        )

        # Sets of values that belong to soft preferences, exclusions, or alternatives (must NOT be turned into hard equality filters!)
        excluded_pairs = {(e.field, str(e.excluded_value).lower()) for e in exclusions}
        soft_pairs = {
            (sp.dimension, str(sp.preferred_value).lower())
            for sp in soft_preferences
            if sp.is_verifiable_field and sp.preferred_value is not None
        }
        alt_fields = {ag.field for ag in alternatives}

        has_browse_cue = EXPRESSION_GROUPS["browse_or_search"].has_match(q) or EXPRESSION_GROUPS[
            "superlative_cue"
        ].has_match(q)
        has_specific_target = any(
            e.entity_type in ("product_id", "product_line") for e in resolved_entities
        ) or EXPRESSION_GROUPS["context_anaphora"].has_match(q)

        is_polar_question = (
            bool(_COPULA_PREFIX_Q_RE.search(raw_q))
            or "?" in raw_q
            or bool(re.search(r"\b(?:hai|hai\s+kya|free)\s*\??$", q))
        ) and not has_browse_cue

        # 1. Top-level commercial facts: price_inr, mrp_inr, discount_inr, stock_status, rating
        price_spans = EXPRESSION_GROUPS["price_inquiry"].matches(q)
        if price_spans and not is_policy_only:
            _add_fact("price_inr", span=price_spans[0])

        mrp_spans = EXPRESSION_GROUPS["mrp_inquiry"].matches(q)
        if mrp_spans and not is_policy_only:
            _add_fact("mrp_inr", span=mrp_spans[0])

        disc_spans = EXPRESSION_GROUPS["discount_inquiry"].matches(q)
        if disc_spans and not is_policy_only:
            _add_fact("discount_inr", alts=["price_inr", "mrp_inr"], span=disc_spans[0])

        stock_fact_spans = EXPRESSION_GROUPS["stock_fact_inquiry"].matches(q)
        mandatory_avail = EXPRESSION_GROUPS["mandatory_availability_filter"].has_match(q) or (
            not is_polar_question
            and not has_specific_target
            and (has_browse_cue or active_sub is not None or active_cat is not None)
            and bool(re.search(r"\bin[\s\-]stock\b", q))
        )
        if mandatory_avail:
            constraints.orderable_only = True
        elif stock_fact_spans and not is_policy_only:
            # Generic Hinglish browse ("10kg dumbbell pair milega kya?") has no specific SKU/line/anaphora and no 'stock' word
            if has_specific_target or "stock" in q or "available" in q:
                # Section 6: "Is this product in stock?" is a stock fact lookup — NEVER exclude out_of_stock!
                _add_fact("stock_status", is_verif=True, span=stock_fact_spans[0])

        if re.search(r"\b(?:what\s+is\s+the\s+rating|kitni\s+rating|rating\s+kya|how\s+many\s+reviews|review\s+count)\b", q):
            _add_fact("rating", alts=["review_count"], span="rating")

        # 2. Populate Product Identity & Taxonomy hard constraints (unless excluded)
        for ent in resolved_entities:
            if ent.entity_type == "product_id":
                if ("product_id", ent.canonical_value.lower()) not in excluded_pairs:
                    constraints.exact_product_id = ent.canonical_value
            elif ent.entity_type == "brand" and not ent.is_ambiguous and "brand" not in alt_fields:
                if ("brand", ent.canonical_value.lower()) not in excluded_pairs and (
                    "brand",
                    ent.canonical_value.lower(),
                ) not in soft_pairs:
                    constraints.brand = ent.canonical_value
            elif ent.entity_type == "product_line":
                if not ent.is_ambiguous or len(ent.candidate_values) == 1:
                    constraints.product_line = ent.canonical_value

        if not is_policy_only:
            if active_sub:
                constraints.sub_category = active_sub
            elif len(category_gate.matched_sub_categories) > 1:
                constraints.sub_categories = list(category_gate.matched_sub_categories)
                if active_cat:
                    constraints.category = active_cat
            elif active_cat and not category_gate.matched_sub_categories:
                constraints.category = active_cat

        # 3. Colour & Material: distinguish pre-nominal selection modifier ("show cotton shirts", "blue mouse bluetooth hai?")
        #    from predicated verification fact ("Is this shirt cotton?", "ye kurta cotton ka hai kya?")
        head_noun_positions = [
            q.find(hn) for hn in category_gate.matched_head_nouns if hn in q
        ]
        last_noun_end = max(
            (pos + len(hn) for pos, hn in ((q.find(h), h) for h in category_gate.matched_head_nouns) if pos != -1),
            default=-1,
        )

        colour_ents = [e for e in resolved_entities if e.entity_type == "colour"]
        material_ents = [e for e in resolved_entities if e.entity_type == "material"]

        def _is_predicated_value_question(val_span: str) -> bool:
            """True when value appears AFTER the head noun in a polar question ('is this shirt cotton?', 'ye shirt blue hai?')."""
            if not is_polar_question or has_browse_cue:
                return False
            v_pos = q.find(val_span.lower())
            if v_pos == -1:
                return False
            if last_noun_end != -1 and v_pos >= last_noun_end:
                return True
            if not head_noun_positions and has_specific_target and re.search(
                rf"\b{re.escape(val_span.lower())}\s*(?:ka\s+)?(?:hai|hai\s+kya)?\s*\??$",
                q,
            ):
                return True
            return False

        def _occurs_outside_exclusions(val_str: str) -> bool:
            rem = q
            for ex in exclusions:
                if ex.source_span:
                    rem = rem.replace(ex.source_span.lower(), " ")
            return bool(re.search(rf"\b{re.escape(val_str.lower())}\b", rem))

        if len(colour_ents) == 1 and not is_comparison and "colour" not in alt_fields:
            c_val = colour_ents[0].canonical_value
            c_excluded = ("colour", c_val.lower()) in excluded_pairs
            if (not c_excluded or _occurs_outside_exclusions(c_val)) and ("colour", c_val.lower()) not in soft_pairs:
                if not c_excluded and _is_predicated_value_question(colour_ents[0].matched_span):
                    _add_fact("colour", expected_val=c_val, is_verif=True, span=colour_ents[0].matched_span)
                else:
                    constraints.attribute_constraints.append(
                        AttributeConstraint(key="colour", op="eq", value=c_val, source_span=colour_ents[0].matched_span)
                    )

        if len(material_ents) == 1 and not is_comparison and "material" not in alt_fields:
            m_val = material_ents[0].canonical_value
            m_excluded = ("material", m_val.lower()) in excluded_pairs
            if (not m_excluded or _occurs_outside_exclusions(m_val)) and ("material", m_val.lower()) not in soft_pairs:
                mat_keys = self._reg.select_for_taxonomy(
                    list(MATERIAL_ATTRIBUTE_KEYS),
                    category=active_cat,
                    sub_category=active_sub,
                )
                primary_mat_k = mat_keys[0]
                alt_mat_ks = [k for k in mat_keys[1:] if k != primary_mat_k]
                if not m_excluded and _is_predicated_value_question(material_ents[0].matched_span):
                    _add_fact(
                        primary_mat_k,
                        alts=alt_mat_ks,
                        expected_val=m_val,
                        is_verif=True,
                        span=material_ents[0].matched_span,
                    )
                else:
                    constraints.attribute_constraints.append(
                        AttributeConstraint(
                            key=primary_mat_k,
                            op="eq",
                            value=m_val,
                            alternative_keys=alt_mat_ks,
                            source_span=material_ents[0].matched_span,
                        )
                    )

        # 4. Scan AttributeRegistry aliases for explicit attribute lookups vs boolean/feature filters
        q_padded = f" {q} "
        matched_attr_spans: list[tuple[int, int]] = []
        existing_constraint_keys = {ac.key for ac in constraints.attribute_constraints}

        # Guard resolved brand/product-line/SKU spans, subcategory head nouns (including compound subcategory names
        # like 'wireless earbuds', 'wired earphones', 'bluetooth speakers'), and numeric spans from being misread
        # as standalone attribute fact requests or impossible attribute filters.
        if not is_policy_only:
            for ent in resolved_entities:
                if ent.entity_type in ("product_id", "brand", "product_line"):
                    for candidate_span in (ent.matched_span.lower(), ent.canonical_value.lower()):
                        if not candidate_span:
                            continue
                        epos = q_padded.find(f" {candidate_span} ")
                        if epos != -1:
                            matched_attr_spans.append((epos + 1, epos + len(candidate_span) + 1))
                    # Also mask CamelCase-decomposed form of product_line (e.g. 'DriftFit' -> 'drift fit')
                    decomp_span = " ".join(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", ent.canonical_value).lower()))
                    if decomp_span:
                        dpos = q_padded.find(f" {decomp_span} ")
                        if dpos != -1:
                            matched_attr_spans.append((dpos + 1, dpos + len(decomp_span) + 1))

            compound_sub_phrases = [
                *category_gate.matched_head_nouns,
                *(sc.lower() for sc in category_gate.matched_sub_categories),
                *(sc.lower().rstrip("s") for sc in category_gate.matched_sub_categories if sc.lower().endswith("s")),
            ]
            for hn in compound_sub_phrases:
                hn_clean = hn.lower().strip()
                if not hn_clean:
                    continue
                hn_pos = q_padded.find(f" {hn_clean} ")
                if hn_pos != -1:
                    matched_attr_spans.append((hn_pos + 1, hn_pos + len(hn_clean) + 1))

            for ne in numeric_expressions:
                ne_norm = " ".join(re.findall(r"[a-z0-9.]+", ne.raw_span.lower()))
                if ne_norm:
                    ne_pos = q_padded.find(f" {ne_norm} ")
                    if ne_pos != -1:
                        matched_attr_spans.append((ne_pos + 1, ne_pos + len(ne_norm) + 1))

        if is_policy_only:
            matched_attr_spans.append((0, len(q_padded)))

        for alias_str, cand_keys in self._reg.sorted_aliases:
            if len(alias_str) < 3 or alias_str in ("colour", "color", "material", "size", "gender"):
                # Handle generic 'colour', 'material', 'sizes' below when paired with interrogatives
                if alias_str in ("colour", "color", "material", "rang", "kapda") and _INTERROGATIVE_ATTR_VALUE_Q_RE.search(q):
                    pass
                else:
                    continue
            needle = f" {alias_str} "
            pos = q_padded.find(needle)
            if pos == -1:
                continue
            s_idx, e_idx = pos + 1, pos + len(needle) - 1
            if any(not (e_idx <= a or s_idx >= b) for a, b in matched_attr_spans):
                continue
            matched_attr_spans.append((s_idx, e_idx))

            chosen = self._reg.select_for_taxonomy(
                cand_keys,
                category=active_cat,
                sub_category=active_sub,
            )
            primary_k = chosen[0]
            alt_ks = chosen[1:]
            spec = self._reg.get(primary_k)
            if spec is None:
                continue

            if (primary_k, "true") in excluded_pairs or any(ex.field == primary_k for ex in exclusions):
                continue

            # Determine whether this attribute alias is a RequestedFact or a hard selection filter:
            # - If it's an interrogative question ("kitni moti", "how much warranty", "ghar pe dho sakte?") OR
            #   a polar verification check on a specific product ("... water resistant hai?", "... paraben free?"),
            #   treat it as a RequestedFact!
            # - If it's a browse/search request ("show water resistant backpacks", "paraben free facewash dikhao",
            #   "induction compatible frying pan chahiye") and boolean-typed, treat it as a hard constraint (=True)!
            is_attr_question = (
                is_polar_question
                or bool(_INTERROGATIVE_ATTR_VALUE_Q_RE.search(q))
                or has_specific_target
            ) and not has_browse_cue

            if is_attr_question:
                expected_check: object = True if ("bool" in spec.value_types and is_polar_question) else None
                # Special check: "bluetooth hai?" on connectivity (string 'bluetooth')
                if primary_k == "connectivity" and "bluetooth" in q:
                    expected_check = "bluetooth"
                _add_fact(
                    primary_k,
                    alts=alt_ks,
                    expected_val=expected_check,
                    is_verif=is_polar_question,
                    span=alias_str,
                )
            elif "bool" in spec.value_types and primary_k not in existing_constraint_keys:
                constraints.attribute_constraints.append(
                    AttributeConstraint(
                        key=primary_k,
                        op="eq",
                        value=True,
                        alternative_keys=alt_ks,
                        source_span=alias_str,
                    )
                )
                existing_constraint_keys.add(primary_k)

        # Generic interrogative requests for sizes, colour, or material ("available sizes?", "what material is this?")
        if _INTERROGATIVE_ATTR_VALUE_Q_RE.search(q):
            if re.search(r"\b(?:sizes?|size\s+options|konse\s+size|kitna\s+bada)\b", q):
                _add_fact("sizes", span="sizes")
            if re.search(r"\b(?:material|fabric|kapda|kis\s+cheez)\b", q) and not material_ents:
                _add_fact("material", span="material")
            if re.search(r"\b(?:colours?|colors?|rang)\b", q) and not colour_ents:
                _add_fact("colour", span="colour")

        # Fallback filter mapping when user refines browse results with 'waterproof ones' -> water_resistant=True
        if (
            not is_policy_only
            and "water_resistant" not in existing_constraint_keys
            and not is_polar_question
            and not any(f.field == "water_resistant" for f in facts)
            and re.search(r"\bwaterproof\s+(?:ones?|options?|items?|products?|backpacks?|bags?|shoes?|sneakers?|speakers?|earbuds?)\b", q)
        ):
            constraints.attribute_constraints.append(
                AttributeConstraint(
                    key="water_resistant",
                    op="eq",
                    value=True,
                    source_span="waterproof->water_resistant",
                )
            )
            existing_constraint_keys.add("water_resistant")

        # 5. Bed size & Gender constraints on applicable categories
        if active_sub == "Bedsheets" and "bed_size" not in existing_constraint_keys:
            bm = _BED_SIZE_RE.search(q)
            if bm:
                constraints.attribute_constraints.append(
                    AttributeConstraint(key="bed_size", op="eq", value=bm.group(1).lower(), source_span=bm.group(0))
                )
                existing_constraint_keys.add("bed_size")

        if (active_cat in ("Apparel", "Footwear")) and "gender" not in existing_constraint_keys:
            gm = _GENDER_RE.search(q)
            if gm:
                constraints.attribute_constraints.append(
                    AttributeConstraint(key="gender", op="eq", value=gm.group(1).lower(), source_span=gm.group(0))
                )
                existing_constraint_keys.add("gender")

        # 6. Apply ParsedNumericExpressions (budgets, ratings, unit constraints, dimensional conversions)
        for num_exp in numeric_expressions:
            if num_exp.role in (NumericRole.PRODUCT_SERIES, NumericRole.MODEL_IDENTIFIER):
                continue

            if num_exp.role == NumericRole.PRICE_BUDGET:
                if num_exp.operator == "between" and num_exp.upper_value is not None:
                    constraints.min_price_inr = int(round(num_exp.value))
                    constraints.max_price_inr = int(round(num_exp.upper_value))
                    constraints.min_price_inclusive = True
                    constraints.max_price_inclusive = True
                elif num_exp.operator == "lt":
                    constraints.max_price_inr = int(round(num_exp.value))
                    constraints.max_price_inclusive = False
                elif num_exp.operator == "lte":
                    constraints.max_price_inr = int(round(num_exp.value))
                    constraints.max_price_inclusive = True
                elif num_exp.operator == "gt":
                    constraints.min_price_inr = int(round(num_exp.value))
                    constraints.min_price_inclusive = False
                elif num_exp.operator == "gte":
                    constraints.min_price_inr = int(round(num_exp.value))
                    constraints.min_price_inclusive = True

            elif num_exp.role == NumericRole.EXACT_PRICE and not is_policy_only:
                if has_browse_cue:
                    constraints.exact_price_inr = int(round(num_exp.value))

            elif num_exp.role == NumericRole.RATING_THRESHOLD:
                constraints.min_rating = float(num_exp.value)

            elif num_exp.mapped_field and not is_comparison:
                target_field = num_exp.mapped_field
                eff_val = (
                    num_exp.converted_value
                    if num_exp.converted_value is not None
                    else num_exp.value
                )
                if target_field == "age_group":
                    eff_val = f"{int(num_exp.value)}+ years"

                spec = self._reg.get(target_field)
                alt_keys = list(spec.related_distinct_keys) if spec else []
                # Keep only dimensionally compatible sibling keys when no conversion occurred
                if num_exp.converted_value is not None:
                    alt_keys = []
                else:
                    same_unit_alts = [
                        rk
                        for rk in alt_keys
                        if (self._reg.get(rk) and self._reg.get(rk).observed_unit == spec.observed_unit)  # type: ignore[union-attr]
                        or (target_field in ("pack_of", "pieces") and rk in ("pack_of", "pieces", "containers"))
                    ]
                    alt_keys = same_unit_alts

                if target_field not in existing_constraint_keys:
                    attr_op = (
                        "gte"
                        if target_field == "fits_laptop_upto_in" and not re.search(r"\bexact(?:ly)?\b", q)
                        else "eq"
                    )
                    constraints.attribute_constraints.append(
                        AttributeConstraint(
                            key=target_field,
                            op=attr_op,
                            value=eff_val,
                            alternative_keys=alt_keys,
                            source_span=num_exp.raw_span,
                        )
                    )
                    existing_constraint_keys.add(target_field)

        # 7. Warranty interpretation (Section 18 — Policy 3.1 applies strictly to missing warranty_months)
        warranty_interp = WarrantyPolicyInterpretation()
        if any(f.field == "warranty_months" for f in facts) or "warranty" in q:
            if re.search(r"\b(?:claim|kaise|how\s+to|kharab|repair|service|defective)\b", q):
                warranty_interp = WarrantyPolicyInterpretation(
                    warranty_queried=True,
                    query_aspect="claim_procedure",
                    missing_attribute_policy_section=None,
                    notes="Warranty claim procedure governed by Policy Section 3.4 (and 1.7 within 30 days).",
                )
            elif re.search(r"\b(?:not\s+cover|does\s+not\s+cover|water\s+damage|liquid|physical\s+damage)\b", q):
                warranty_interp = WarrantyPolicyInterpretation(
                    warranty_queried=True,
                    query_aspect="exclusions",
                    missing_attribute_policy_section=None,
                    notes="Warranty exclusions governed by Policy Section 3.3.",
                )
            elif re.search(r"\b(?:what\s+does\s+warranty\s+cover|manufacturing\s+defect)\b", q):
                warranty_interp = WarrantyPolicyInterpretation(
                    warranty_queried=True,
                    query_aspect="coverage_scope",
                    missing_attribute_policy_section=None,
                    notes="Warranty coverage scope governed by Policy Section 3.2.",
                )
            else:
                warranty_interp = WarrantyPolicyInterpretation(
                    warranty_queried=True,
                    query_aspect="duration_or_eligibility",
                    missing_attribute_policy_section="3.1",
                    notes=(
                        "Per Policy Section 3.1, if warranty_months is absent on a product, "
                        "the product carries no brand warranty (must cite '3.1'; still covered by 30-day return policy)."
                    ),
                )

        # If a specific product was looked up with no explicit fact mentioned ("Chargit QuillBolt red earphones"),
        # default requested fact is price_inr + stock_status so downstream lookup has complete commercial facts.
        if (
            not facts
            and not is_policy_only
            and not has_browse_cue
            and not is_comparison
            and (constraints.exact_product_id or constraints.product_line)
        ):
            _add_fact("price_inr", span="implicit_product_lookup")
            _add_fact("stock_status", span="implicit_product_lookup")

        return AttributeMappingOutcome(
            requested_facts=facts,
            hard_constraints=constraints,
            warranty_interpretation=warranty_interp,
        )
