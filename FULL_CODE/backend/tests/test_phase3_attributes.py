"""Phase 3 tests for 158-key AttributeRegistry, requested facts vs constraints, and Policy 3.1 warranty."""

from __future__ import annotations

from pathlib import Path

from app.intelligence.attribute_registry import get_cached_attribute_registry
from app.intelligence.query_planner import QueryPlanner


def test_attribute_registry_covers_all_158_catalogue_keys(isolated_official_db: Path) -> None:
    reg = get_cached_attribute_registry(isolated_official_db)
    stats = reg.stats()
    assert stats["total_attribute_keys"] == 158

    # Taxonomy-aware disambiguation between related-but-distinct fields
    assert reg.select_for_taxonomy(["output_w", "wattage_w"], sub_category="Chargers")[0] == "output_w"
    assert reg.select_for_taxonomy(["output_w", "wattage_w"], sub_category="Induction Cooktops")[0] == "wattage_w"
    assert reg.select_for_taxonomy(["volume_ml", "capacity_ml"], sub_category="Face Wash")[0] == "volume_ml"
    assert reg.select_for_taxonomy(["volume_ml", "capacity_ml"], sub_category="Shaker Bottles")[0] == "capacity_ml"

    # Missing-value semantics: only warranty_months carries Policy 3.1 exception
    w_spec = reg.get("warranty_months")
    assert w_spec is not None
    assert "policy_3_1" in w_spec.missing_value_semantics
    for k, spec in reg.specs.items():
        if k != "warranty_months":
            assert "policy_3_1" not in spec.missing_value_semantics


def test_requested_facts_versus_selection_constraints_separation(phase3_planner: QueryPlanner) -> None:
    # 1. "Is this product in stock?" -> stock fact lookup; MUST NOT set orderable_only=True
    p_stock_q = phase3_planner.plan("Is Ghoomo EmberMini maroon wallet in stock?")
    assert any(rf.field == "stock_status" for rf in p_stock_q.requested_facts)
    assert p_stock_q.hard_constraints.orderable_only is False

    # 2. "Show only products in stock" -> mandatory availability filter
    p_stock_f = phase3_planner.plan("Show only in-stock running shoes from Trailnest")
    assert p_stock_f.hard_constraints.orderable_only is True
    assert not any(rf.field == "stock_status" for rf in p_stock_f.requested_facts)

    # 3. "Is this kurti cotton?" -> predicated material fact verification, NOT a material filter
    p_mat_q = phase3_planner.plan("Is Threadcraft Ruhaani charcoal kurti cotton?")
    mat_facts = [rf for rf in p_mat_q.requested_facts if rf.field == "material"]
    assert len(mat_facts) == 1
    assert mat_facts[0].is_verification_question is True
    assert mat_facts[0].expected_value_check == "cotton"
    assert not any(ac.key == "material" for ac in p_mat_q.hard_constraints.attribute_constraints)
    # Note pre-nominal modifier 'charcoal' before 'kurti' remains an identifying selection constraint
    assert any(ac.key == "colour" and ac.value == "charcoal" for ac in p_mat_q.hard_constraints.attribute_constraints)

    # 4. "Show cotton kurtis" -> mandatory material constraint
    p_mat_f = phase3_planner.plan("Show cotton kurtis for women")
    assert any(ac.key == "material" and ac.value == "cotton" for ac in p_mat_f.hard_constraints.attribute_constraints)
    assert not any(rf.field == "material" for rf in p_mat_f.requested_facts)


def test_bilingual_attribute_mappings_and_policy_3_1_warranty_exception(phase3_planner: QueryPlanner) -> None:
    assert any(rf.field == "thickness_mm" for rf in phase3_planner.plan("Strikeforce VistaAir yoga mat kitni moti hai?").requested_facts)
    assert any(rf.field == "care" for rf in phase3_planner.plan("ye kurti ghar pe dho sakte hain kya SKU-00SJAYZZ?").requested_facts)
    assert any(rf.field == "shoe_compartment" for rf in phase3_planner.plan("Does the gym bag have a shoe compartment?").requested_facts)
    assert any(rf.field == "connectivity" for rf in phase3_planner.plan("Chargit quillmax 900 keyboard connectivity").requested_facts)

    # Warranty duration lookup carries Policy 3.1 exception metadata, whereas non-warranty attributes never do
    p_warr = phase3_planner.plan("Does Threadcraft Ruhaani kurti have a brand warranty?")
    w_facts = [rf for rf in p_warr.requested_facts if rf.field == "warranty_months"]
    assert len(w_facts) == 1
    assert w_facts[0].policy_exception_section == "3.1"
    assert p_warr.warranty_interpretation.warranty_queried is True
    assert p_warr.warranty_interpretation.missing_attribute_policy_section == "3.1"

    p_thick = phase3_planner.plan("What is the thickness of SKU-082C2TNO?")
    assert all(rf.policy_exception_section is None for rf in p_thick.requested_facts)
    assert p_thick.warranty_interpretation.warranty_queried is False
