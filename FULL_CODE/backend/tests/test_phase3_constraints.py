"""Phase 3 tests for budget boundaries, model-number guards, unit conversions, negations, preferences, and validation."""

from __future__ import annotations

from app.intelligence.contracts import NumericRole, RequirementStrength
from app.intelligence.query_planner import QueryPlanner


def test_strict_versus_inclusive_budget_boundaries(phase3_planner: QueryPlanner) -> None:
    # Strict upper bounds (<)
    for strict_lt_q in ("Show shirts under ₹1,000", "Show shirts below Rs 1000", "shirts ₹1000 se kam dikhao"):
        hc = phase3_planner.plan(strict_lt_q).hard_constraints
        assert hc.max_price_inr == 1000 and hc.max_price_inclusive is False, strict_lt_q

    # Inclusive upper bounds (<=)
    for inc_lte_q in ("Show shirts up to ₹1000", "Show shirts at most 1k", "shirts ₹1000 tak dikhao"):
        hc = phase3_planner.plan(inc_lte_q).hard_constraints
        assert hc.max_price_inr == 1000 and hc.max_price_inclusive is True, inc_lte_q

    # Strict lower bounds (>) vs Inclusive lower bounds (>=) vs Range (between)
    hc_gt = phase3_planner.plan("Show jackets above ₹2000").hard_constraints
    assert hc_gt.min_price_inr == 2000 and hc_gt.min_price_inclusive is False

    hc_gt_hi = phase3_planner.plan("sarees ₹1500 se zyada dikhao").hard_constraints
    assert hc_gt_hi.min_price_inr == 1500 and hc_gt_hi.min_price_inclusive is False

    hc_gte = phase3_planner.plan("Show jackets at least ₹2000").hard_constraints
    assert hc_gte.min_price_inr == 2000 and hc_gte.min_price_inclusive is True

    hc_btw = phase3_planner.plan("Show running shoes between ₹1500 and ₹3000").hard_constraints
    assert hc_btw.min_price_inr == 1500 and hc_btw.max_price_inr == 3000
    assert hc_btw.min_price_inclusive is True and hc_btw.max_price_inclusive is True

    # Colloquial 'ke andar' exposes boundary_uncertain signal
    p_colloq = phase3_planner.plan("chappals dikhao ₹600 ke andar")
    assert p_colloq.hard_constraints.max_price_inr == 600
    assert any(ne.boundary_uncertain for ne in p_colloq.numeric_expressions)


def test_model_number_protection_and_dimensional_unit_conversions(phase3_planner: QueryPlanner) -> None:
    # Model series identifiers (900, 700, 200, X2) must NEVER become rupee budgets
    for q in (
        "What is the price of Chargit QuillMax 900?",
        "Is Sonique TerraAir 700 in stock?",
        "Wattage of Pavana ZephyrFusion 200 toaster?",
        "Check X2 wireless mouse stock",
    ):
        plan = phase3_planner.plan(q)
        assert plan.hard_constraints.max_price_inr is None, q
        assert plan.hard_constraints.min_price_inr is None, q
        assert plan.hard_constraints.exact_price_inr is None, q

    # Dimensionally valid unit conversions: 0.5 L -> 500 ml on Shaker Bottles; 0.6 cm -> 6 mm on Yoga Mats; 2 years -> 24 months
    p_shaker = phase3_planner.plan("Show 0.5 L shaker bottles")
    assert any(ac.key == "capacity_ml" and ac.value == 500 for ac in p_shaker.hard_constraints.attribute_constraints)

    p_mat = phase3_planner.plan("Show 0.6 cm yoga mats")
    assert any(ac.key == "thickness_mm" and ac.value == 6 for ac in p_mat.hard_constraints.attribute_constraints)

    p_warr = phase3_planner.plan("Show toasters with 2 years warranty")
    assert any(
        ne.role == NumericRole.WARRANTY_DURATION and ne.converted_value == 24
        for ne in p_warr.numeric_expressions
    )


def test_negation_exclusions_alternatives_soft_preferences_and_validator(phase3_planner: QueryPlanner) -> None:
    # English & Hinglish exclusions
    assert any(ex.field == "colour" and ex.excluded_value == "black" for ex in phase3_planner.plan("Show t-shirts under ₹800 not black").exclusions)
    assert any(ex.field == "material" and ex.excluded_value == "polyester" for ex in phase3_planner.plan("kurtas polyester mat dikhana").exclusions)
    assert any(ex.field == "has_mic" and ex.excluded_value is True for ex in phase3_planner.plan("wired earphones bina mic dikhao").exclusions)

    # Positive '... free' attributes must NOT be treated as exclusions, and must map to boolean=True filters
    p_pf = phase3_planner.plan("Show paraben free face wash")
    assert p_pf.exclusions == []
    assert any(ac.key == "paraben_free" and ac.value is True for ac in p_pf.hard_constraints.attribute_constraints)

    # Disjunctive alternatives vs soft preferences
    p_alt = phase3_planner.plan("Show black or blue backpacks under ₹2000")
    assert p_alt.comparison is None
    assert len(p_alt.alternative_constraint_groups) == 1
    assert p_alt.alternative_constraint_groups[0].field == "colour"
    assert set(p_alt.alternative_constraint_groups[0].acceptable_values) == {"black", "blue"}

    p_pref = phase3_planner.plan("Show shirts under ₹1200, prefer cotton")
    assert any(
        sp.dimension == "material" and sp.preferred_value == "cotton" and sp.strength == RequirementStrength.PREFERRED
        for sp in p_pref.soft_preferences
    )
    assert not any(ac.key == "material" for ac in p_pref.hard_constraints.attribute_constraints)

    # Subjective soft preference must NOT invent a catalogue attribute constraint
    p_subj = phase3_planner.plan("Show something comfortable in walking shoes")
    assert any(not sp.is_verifiable_field for sp in p_subj.soft_preferences)
    assert p_subj.hard_constraints.attribute_constraints == []

    # QueryPlanValidator contradiction checks
    for contra_q in (
        "Show backpacks above ₹2000 and under ₹1000",
        "Show blue cotton shirts not blue",
        "Show cotton and polyester t-shirts",
        "Show pressure cookers between ₹4000 and ₹2000",
    ):
        cp = phase3_planner.plan(contra_q)
        assert cp.validation.is_valid is False, contra_q
        assert len(cp.validation.contradictions) >= 1, contra_q
