"""Phase 3 tests for separated comparison target plans, missing criteria, and superlative operations."""

from __future__ import annotations

from app.intelligence.contracts import IntelligenceParseRequest, QueryIntent
from app.intelligence.intelligence_service import IntelligenceService
from app.intelligence.query_planner import QueryPlanner


def test_separated_comparison_targets_and_missing_better_criterion(
    phase3_planner: QueryPlanner,
    phase3_intelligence_service: IntelligenceService,
) -> None:
    # Colour comparison: two separated colour branches, never merged into an impossible AND filter
    p_col = phase3_planner.plan("Which is cheaper, the purple one or teal one in water bottles?")
    assert p_col.primary_intent == QueryIntent.PRODUCT_COMPARISON
    assert p_col.comparison is not None
    assert p_col.comparison.comparison_type == "colour"
    assert "price_inr" in p_col.comparison.criterion_fields
    assert p_col.comparison.criterion_missing is False
    assert len(p_col.comparison.targets) == 2

    branch_colours = [
        [ac.value for ac in t.constraints.attribute_constraints if ac.key == "colour"]
        for t in p_col.comparison.targets
    ]
    assert branch_colours == [["purple"], ["teal"]]

    # Execute comparison through IntelligenceService.analyze -> both sides return candidates
    analyzed = phase3_intelligence_service.analyze(
        IntelligenceParseRequest(
            query="Which is cheaper, the purple one or teal one in water bottles?",
            limit=5,
        )
    )
    assert analyzed.product_retrieval is not None
    assert len(analyzed.product_retrieval.comparison_targets) == 2
    assert all(side.eligible_count >= 1 for side in analyzed.product_retrieval.comparison_targets)

    # Subjective 'better' without criterion flags criterion_missing=True and MISSING_COMPARISON_CRITERION
    p_better = phase3_planner.plan("Which is better, Jholi or Trekora backpack?")
    assert p_better.primary_intent == QueryIntent.PRODUCT_COMPARISON
    assert p_better.comparison is not None
    assert p_better.comparison.criterion_missing is True
    assert any(a.code == "MISSING_COMPARISON_CRITERION" for a in p_better.ambiguity_signals)


def test_superlative_mapping_and_unsupported_superlative_guard(
    phase3_planner: QueryPlanner,
    phase3_intelligence_service: IntelligenceService,
) -> None:
    p_cheap = phase3_planner.plan("sabse sasta 65W charger dikhao")
    assert p_cheap.primary_intent == QueryIntent.PRODUCT_SUPERLATIVE
    assert p_cheap.superlative is not None and p_cheap.superlative.kind == "cheapest"
    assert any(ac.key == "output_w" and ac.value == 65 for ac in p_cheap.hard_constraints.attribute_constraints)

    p_thick = phase3_planner.plan("Show the thickest yoga mat")
    assert p_thick.superlative is not None
    assert p_thick.superlative.kind == "largest_attribute"
    assert p_thick.superlative.attribute_key == "thickness_mm"

    # End-to-end superlative execution over full eligible set returns authoritative max thickness (10 mm)
    res_thick = phase3_intelligence_service.analyze(
        IntelligenceParseRequest(query="Show the thickest yoga mat", limit=5)
    )
    assert res_thick.product_retrieval is not None
    assert res_thick.product_retrieval.ranked_candidates
    top_mat = res_thick.product_retrieval.ranked_candidates[0].product
    assert top_mat.attributes["thickness_mm"] == 10

    # Unsupported ranking dimension ("most popular") must NOT fabricate an attribute ranking
    p_unmapped = phase3_planner.plan("Show the most popular cotton shirt")
    assert p_unmapped.superlative is None
    assert any(a.code == "UNSUPPORTED_SUPERLATIVE_DIMENSION" for a in p_unmapped.ambiguity_signals)
