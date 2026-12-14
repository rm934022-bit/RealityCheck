"""Phase 3 Query Intelligence Benchmark Evaluator.

Evaluates QueryPlanner and IntelligenceService against independently authored
synthetic evaluation cases (`evaluation/intelligence_cases.jsonl`) across all 14
required Phase 3 metrics, and optionally runs read-only development-set diagnostics
using `data/questions_dev.csv` + `data/questions_dev_truth.jsonl` strictly inside
evaluation code.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

FULL_CODE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.intelligence.attribute_registry import get_cached_attribute_registry  # noqa: E402
from app.intelligence.contracts import (  # noqa: E402
    IntelligenceParseRequest,
    PreviousConversationState,
    QueryIntent,
    QueryPlan,
)
from app.intelligence.intelligence_service import IntelligenceService  # noqa: E402
from app.intelligence.policy_topic_registry import PolicyTopicRegistry  # noqa: E402
from app.intelligence.query_planner import QueryPlanner  # noqa: E402
from app.retrieval.lexicon import CatalogueLexicon  # noqa: E402


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def _prf1(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = _safe_div(tp, tp + fp)
    r = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * p * r, p + r)
    return {
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _extract_mapped_attributes_from_plan(plan: QueryPlan) -> set[str]:
    mapped: set[str] = set()
    for rf in plan.requested_facts:
        if rf.source_span != "implicit_product_lookup":
            mapped.add(rf.field)
            mapped.update(rf.alternative_fields)
    for ac in plan.hard_constraints.attribute_constraints:
        mapped.add(ac.key)
        mapped.update(ac.alternative_keys)
    for ne in plan.numeric_expressions:
        if ne.mapped_field:
            mapped.add(ne.mapped_field)
    if plan.superlative and plan.superlative.attribute_key:
        mapped.add(plan.superlative.attribute_key)
    if plan.comparison:
        mapped.update(plan.comparison.criterion_fields)
    return mapped


def evaluate_synthetic_cases(
    planner: QueryPlanner,
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    # Warm-up call so one-time regex/cache touches don't skew per-case parsing latency
    _ = planner.plan("Warm up query cotton shirt under ₹1000")

    total_cases = len(cases)
    intent_correct = 0
    y_true_intents: list[str] = []
    y_pred_intents: list[str] = []
    secondary_intent_checks = 0
    secondary_intent_hits = 0

    lang_checks = 0
    lang_hits = 0

    fact_tp = 0
    fact_fp = 0
    fact_fn = 0
    fact_cases = 0
    fact_exact_cases = 0

    attr_cases = 0
    attr_case_hits = 0
    attr_items_total = 0
    attr_items_hits = 0

    num_cases = 0
    num_case_hits = 0
    num_items_total = 0
    num_items_hits = 0

    budget_cases = 0
    budget_hits = 0

    neg_cases = 0
    neg_hits = 0

    ent_cases = 0
    ent_case_hits = 0
    ent_items_total = 0
    ent_items_hits = 0

    comp_cases = 0
    comp_hits = 0

    sup_cases = 0
    sup_hits = 0

    pol_cases = 0
    pol_hits = 0

    ctx_tp = ctx_fp = ctx_fn = ctx_tn = 0
    unsup_tp = unsup_fp = unsup_fn = unsup_tn = 0
    unsup_reason_total = 0
    unsup_reason_hits = 0

    contra_cases = 0
    contra_hits = 0

    latencies_ms: list[float] = []
    failures: list[dict[str, Any]] = []
    category_breakdown: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "all_checks_passed": 0})

    for row in cases:
        cid = row["case_id"]
        cat_tag = row["category_tag"]
        query = row["query"]
        prev_raw = row.get("previous_state")
        prev_state = PreviousConversationState.model_validate(prev_raw) if prev_raw else None
        exp = row["expected"]

        t0 = time.perf_counter()
        plan = planner.plan(query, previous_state=prev_state)
        measured_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(measured_ms)

        case_issues: list[str] = []

        # 1 & 2. Intent classification
        exp_intent = exp["primary_intent"]
        pred_intent = plan.primary_intent.value
        y_true_intents.append(exp_intent)
        y_pred_intents.append(pred_intent)
        if pred_intent == exp_intent:
            intent_correct += 1
        else:
            case_issues.append(f"primary_intent: expected={exp_intent}, got={pred_intent} (sec={[s.value for s in plan.secondary_intents]})")

        if exp.get("secondary_intents_include"):
            secondary_intent_checks += 1
            pred_all_intents = {plan.primary_intent.value} | {s.value for s in plan.secondary_intents}
            missing_sec = [si for si in exp["secondary_intents_include"] if si not in pred_all_intents]
            if not missing_sec:
                secondary_intent_hits += 1
            else:
                case_issues.append(f"missing_secondary_intents: {missing_sec} not in {sorted(pred_all_intents)}")

        if exp.get("language"):
            lang_checks += 1
            if plan.detected_language.value == exp["language"]:
                lang_hits += 1
            else:
                case_issues.append(f"language: expected={exp['language']}, got={plan.detected_language.value}")

        # 3. Requested fact extraction precision & recall
        if exp.get("requested_facts") is not None:
            fact_cases += 1
            exp_facts = set(exp["requested_facts"])
            pred_facts = {
                rf.field
                for rf in plan.requested_facts
                if rf.source_span != "implicit_product_lookup"
            }
            tp = len(exp_facts & pred_facts)
            fp = len(pred_facts - exp_facts)
            fn = len(exp_facts - pred_facts)
            fact_tp += tp
            fact_fp += fp
            fact_fn += fn
            if exp_facts == pred_facts:
                fact_exact_cases += 1
            else:
                case_issues.append(f"requested_facts: expected={sorted(exp_facts)}, got={sorted(pred_facts)}")

        # 4. Attribute mapping accuracy
        if exp.get("mapped_attributes") is not None:
            attr_cases += 1
            mapped_set = _extract_mapped_attributes_from_plan(plan)
            exp_attrs = list(exp["mapped_attributes"])
            hits_here = sum(1 for a in exp_attrs if a in mapped_set)
            attr_items_total += len(exp_attrs)
            attr_items_hits += hits_here
            if hits_here == len(exp_attrs):
                attr_case_hits += 1
            else:
                case_issues.append(f"mapped_attributes: expected={exp_attrs}, got={sorted(mapped_set)}")

        # 5. Numeric extraction accuracy
        if exp.get("numeric_checks") is not None:
            num_cases += 1
            checks = exp["numeric_checks"]
            all_num_ok = True
            for chk in checks:
                num_items_total += 1
                matched_ne = False
                for ne in plan.numeric_expressions:
                    role_ok = ("role" not in chk) or (ne.role.value == chk["role"])
                    val_ok = ("value" not in chk) or (abs(ne.value - float(chk["value"])) < 1e-6)
                    cval_ok = ("converted_value" not in chk) or (
                        ne.converted_value is not None and abs(ne.converted_value - float(chk["converted_value"])) < 1e-6
                    )
                    fld_ok = ("mapped_field" not in chk) or (ne.mapped_field == chk["mapped_field"])
                    if role_ok and val_ok and cval_ok and fld_ok:
                        matched_ne = True
                        break
                if matched_ne:
                    num_items_hits += 1
                else:
                    all_num_ok = False
            if all_num_ok:
                num_case_hits += 1
            else:
                case_issues.append(
                    f"numeric_checks: expected={checks}, got={[ne.model_dump() for ne in plan.numeric_expressions]}"
                )

        # 6. Budget operator accuracy (strict vs inclusive boundaries + model-number non-budget protection)
        if exp.get("budget") is not None:
            budget_cases += 1
            eb = exp["budget"]
            hc = plan.hard_constraints
            got_b = {
                "min_price_inr": hc.min_price_inr,
                "max_price_inr": hc.max_price_inr,
                "min_price_inclusive": hc.min_price_inclusive,
                "max_price_inclusive": hc.max_price_inclusive,
            }
            if got_b == eb:
                budget_hits += 1
            else:
                case_issues.append(f"budget: expected={eb}, got={got_b}")

        # 7. Negation & exclusion accuracy
        if exp.get("exclusions") is not None:
            neg_cases += 1
            exp_excl = {(str(k), str(v).lower()) for k, v in exp["exclusions"]}
            got_excl = {(ex.field, str(ex.excluded_value).lower()) for ex in plan.exclusions}
            if exp_excl == got_excl:
                neg_hits += 1
            else:
                case_issues.append(f"exclusions: expected={sorted(exp_excl)}, got={sorted(got_excl)}")

        # 8. Entity resolution accuracy
        if exp.get("entities") is not None:
            ent_cases += 1
            got_ents = {(e.entity_type, e.canonical_value) for e in plan.resolved_entities}
            exp_ents = [(d["entity_type"], d["canonical_value"]) for d in exp["entities"]]
            e_hits = sum(1 for pair in exp_ents if pair in got_ents)
            ent_items_total += len(exp_ents)
            ent_items_hits += e_hits
            if e_hits == len(exp_ents):
                ent_case_hits += 1
            else:
                case_issues.append(f"entities: expected={exp_ents}, got={sorted(got_ents)}")

        # 9. Comparison target accuracy
        if exp.get("comparison") is not None:
            comp_cases += 1
            ec = exp["comparison"]
            cs = plan.comparison
            comp_ok = cs is not None and len(cs.targets) >= ec.get("min_targets", 2)
            if comp_ok and cs is not None:
                # Targets must NOT be collapsed into identical constraint objects
                constraint_sigs = {
                    json.dumps(t.constraints.model_dump(), sort_keys=True) for t in cs.targets
                }
                if len(constraint_sigs) < 2:
                    comp_ok = False
                if "missing_criterion" in ec and cs.criterion_missing != ec["missing_criterion"]:
                    comp_ok = False
                if ec.get("criterion_field") and ec["criterion_field"] not in cs.criterion_fields:
                    comp_ok = False
            if comp_ok:
                comp_hits += 1
            else:
                case_issues.append(
                    f"comparison: expected={ec}, got={cs.model_dump() if cs else None}"
                )

        # 10. Superlative detection accuracy
        if exp.get("superlative") is not None:
            sup_cases += 1
            es = exp["superlative"]
            if es.get("unmapped_expected"):
                has_unmapped_sig = any(
                    a.code in ("UNSUPPORTED_SUPERLATIVE_DIMENSION", "UNMAPPED_SUPERLATIVE_CRITERION")
                    for a in plan.ambiguity_signals
                )
                if plan.superlative is None and has_unmapped_sig:
                    sup_hits += 1
                else:
                    case_issues.append(
                        f"superlative(unmapped): got spec={plan.superlative}, ambig={[a.code for a in plan.ambiguity_signals]}"
                    )
            else:
                sp = plan.superlative
                if (
                    sp is not None
                    and sp.kind == es["kind"]
                    and sp.attribute_key == es.get("attribute_key")
                ):
                    sup_hits += 1
                else:
                    case_issues.append(
                        f"superlative: expected={es}, got={sp.model_dump() if sp else None}"
                    )

        # 11. Policy topic accuracy
        if exp.get("policy_sections") is not None:
            pol_cases += 1
            exp_secs = set(exp["policy_sections"])
            got_secs = {sid for pt in plan.policy_topics for sid in pt.section_ids}
            got_secs.update(
                u.policy_redirect_section
                for u in plan.unsupported_signals
                if u.policy_redirect_section
            )
            if exp_secs.issubset(got_secs):
                pol_hits += 1
            else:
                case_issues.append(f"policy_sections: expected={sorted(exp_secs)}, got={sorted(got_secs)}")

        # 12. Context reference detection
        exp_ctx = bool(exp.get("has_context_ref", False))
        got_ctx = bool(plan.context_references)
        if exp_ctx and got_ctx:
            ctx_tp += 1
        elif not exp_ctx and got_ctx:
            ctx_fp += 1
            case_issues.append(f"unexpected_context_ref: {[r.reference_type for r in plan.context_references]}")
        elif exp_ctx and not got_ctx:
            ctx_fn += 1
            case_issues.append("missed_context_ref")
        else:
            ctx_tn += 1

        # 13. Unsupported request detection
        exp_unsup = bool(exp.get("is_unsupported", False))
        blocking_unsup = [u for u in plan.unsupported_signals if u.policy_redirect_section is None]
        got_unsup = bool(blocking_unsup)
        if exp_unsup and got_unsup:
            unsup_tp += 1
        elif not exp_unsup and got_unsup:
            unsup_fp += 1
            case_issues.append(f"unexpected_unsupported: {[u.reason_code for u in blocking_unsup]}")
        elif exp_unsup and not got_unsup:
            unsup_fn += 1
            case_issues.append("missed_unsupported_request")
        else:
            unsup_tn += 1

        if exp.get("unsupported_reason"):
            unsup_reason_total += 1
            got_reasons = {u.reason_code for u in plan.unsupported_signals}
            if exp["unsupported_reason"] in got_reasons:
                unsup_reason_hits += 1
            else:
                case_issues.append(
                    f"unsupported_reason: expected={exp['unsupported_reason']}, got={sorted(got_reasons)}"
                )

        # Contradiction validation check
        if exp.get("contradiction_expected"):
            contra_cases += 1
            has_contra = bool(plan.validation.contradictions) or any(
                a.code == "CONTRADICTORY_CONSTRAINTS" for a in plan.ambiguity_signals
            )
            if has_contra:
                contra_hits += 1
            else:
                case_issues.append("missed_contradiction")

        category_breakdown[cat_tag]["total"] += 1
        if not case_issues:
            category_breakdown[cat_tag]["all_checks_passed"] += 1
        else:
            failures.append(
                {
                    "case_id": cid,
                    "category_tag": cat_tag,
                    "query": query,
                    "issues": case_issues,
                }
            )

    # Compute macro F1 across all intent classes present in ground truth or predictions
    observed_intents = sorted(set(y_true_intents) | set(y_pred_intents))
    per_intent_metrics: dict[str, dict[str, Any]] = {}
    f1_list: list[float] = []
    true_counts = Counter(y_true_intents)
    for icls in observed_intents:
        tp = sum(1 for yt, yp in zip(y_true_intents, y_pred_intents) if yt == icls and yp == icls)
        fp = sum(1 for yt, yp in zip(y_true_intents, y_pred_intents) if yt != icls and yp == icls)
        fn = sum(1 for yt, yp in zip(y_true_intents, y_pred_intents) if yt == icls and yp != icls)
        m = _prf1(tp, fp, fn)
        m["support"] = true_counts[icls]
        per_intent_metrics[icls] = m
        if true_counts[icls] > 0:
            f1_list.append(m["f1"])

    macro_f1 = round(statistics.mean(f1_list), 4) if f1_list else 0.0
    sorted_lat = sorted(latencies_ms)

    return {
        "total_cases": total_cases,
        "cases_passing_all_checks": total_cases - len(failures),
        "case_pass_rate": round(_safe_div(total_cases - len(failures), total_cases), 4),
        "metrics": {
            "1_intent_classification_accuracy": {
                "accuracy": round(_safe_div(intent_correct, total_cases), 4),
                "correct": intent_correct,
                "denominator": total_cases,
                "secondary_intent_inclusion_accuracy": round(
                    _safe_div(secondary_intent_hits, secondary_intent_checks), 4
                ),
                "secondary_intent_denominator": secondary_intent_checks,
            },
            "2_intent_macro_f1": {
                "macro_f1": macro_f1,
                "evaluated_intent_classes": len(f1_list),
                "per_intent": per_intent_metrics,
            },
            "3_requested_fact_extraction": {
                **_prf1(fact_tp, fact_fp, fact_fn),
                "exact_case_accuracy": round(_safe_div(fact_exact_cases, fact_cases), 4),
                "evaluated_cases": fact_cases,
            },
            "4_attribute_mapping_accuracy": {
                "item_accuracy": round(_safe_div(attr_items_hits, attr_items_total), 4),
                "item_hits": attr_items_hits,
                "item_denominator": attr_items_total,
                "case_accuracy": round(_safe_div(attr_case_hits, attr_cases), 4),
                "case_denominator": attr_cases,
            },
            "5_numeric_extraction_accuracy": {
                "item_accuracy": round(_safe_div(num_items_hits, num_items_total), 4),
                "item_hits": num_items_hits,
                "item_denominator": num_items_total,
                "case_accuracy": round(_safe_div(num_case_hits, num_cases), 4),
                "case_denominator": num_cases,
            },
            "6_budget_operator_accuracy": {
                "accuracy": round(_safe_div(budget_hits, budget_cases), 4),
                "correct": budget_hits,
                "denominator": budget_cases,
            },
            "7_negation_accuracy": {
                "accuracy": round(_safe_div(neg_hits, neg_cases), 4),
                "correct": neg_hits,
                "denominator": neg_cases,
            },
            "8_entity_resolution_accuracy": {
                "item_accuracy": round(_safe_div(ent_items_hits, ent_items_total), 4),
                "item_hits": ent_items_hits,
                "item_denominator": ent_items_total,
                "case_accuracy": round(_safe_div(ent_case_hits, ent_cases), 4),
                "case_denominator": ent_cases,
            },
            "9_comparison_target_accuracy": {
                "accuracy": round(_safe_div(comp_hits, comp_cases), 4),
                "correct": comp_hits,
                "denominator": comp_cases,
            },
            "10_superlative_detection_accuracy": {
                "accuracy": round(_safe_div(sup_hits, sup_cases), 4),
                "correct": sup_hits,
                "denominator": sup_cases,
            },
            "11_policy_topic_accuracy": {
                "accuracy": round(_safe_div(pol_hits, pol_cases), 4),
                "correct": pol_hits,
                "denominator": pol_cases,
            },
            "12_context_reference_detection": {
                **_prf1(ctx_tp, ctx_fp, ctx_fn),
                "accuracy": round(_safe_div(ctx_tp + ctx_tn, total_cases), 4),
                "tn": ctx_tn,
                "denominator": total_cases,
            },
            "13_unsupported_request_detection": {
                **_prf1(unsup_tp, unsup_fp, unsup_fn),
                "accuracy": round(_safe_div(unsup_tp + unsup_tn, total_cases), 4),
                "tn": unsup_tn,
                "denominator": total_cases,
                "reason_code_accuracy": round(_safe_div(unsup_reason_hits, unsup_reason_total), 4),
                "reason_code_denominator": unsup_reason_total,
            },
            "14_parsing_latency_ms": {
                "mean_ms": round(statistics.mean(sorted_lat), 3) if sorted_lat else 0.0,
                "median_p50_ms": round(_percentile(sorted_lat, 50.0), 3),
                "p95_ms": round(_percentile(sorted_lat, 95.0), 3),
                "min_ms": round(sorted_lat[0], 3) if sorted_lat else 0.0,
                "max_ms": round(sorted_lat[-1], 3) if sorted_lat else 0.0,
            },
            "supplementary": {
                "language_detection_accuracy": round(_safe_div(lang_hits, lang_checks), 4),
                "language_denominator": lang_checks,
                "contradiction_detection_accuracy": round(_safe_div(contra_hits, contra_cases), 4),
                "contradiction_denominator": contra_cases,
            },
        },
        "category_breakdown": dict(sorted(category_breakdown.items())),
        "failures": failures,
    }


def measure_analyze_split_latency(
    intel_service: IntelligenceService,
    sample_queries: list[str],
) -> dict[str, float]:
    # Warm-up
    _ = intel_service.analyze(IntelligenceParseRequest(query="Show cotton shirts under ₹1000", limit=5))
    parse_times: list[float] = []
    ret_times: list[float] = []
    tot_times: list[float] = []
    for q in sample_queries:
        resp = intel_service.analyze(IntelligenceParseRequest(query=q, limit=5))
        parse_times.append(resp.parsing_latency_ms)
        ret_times.append(resp.retrieval_latency_ms)
        tot_times.append(resp.total_latency_ms)
    return {
        "sample_size": len(sample_queries),
        "mean_parsing_ms": round(statistics.mean(parse_times), 3),
        "p95_parsing_ms": round(_percentile(sorted(parse_times), 95.0), 3),
        "mean_retrieval_ms": round(statistics.mean(ret_times), 3),
        "p95_retrieval_ms": round(_percentile(sorted(ret_times), 95.0), 3),
        "mean_total_ms": round(statistics.mean(tot_times), 3),
        "p95_total_ms": round(_percentile(sorted(tot_times), 95.0), 3),
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    syn = report["synthetic_benchmark"]
    m = syn["metrics"]
    lat = m["14_parsing_latency_ms"]
    split = report["end_to_end_analyze_latency"]

    lines = [
        "# RealityCheck 2.0 — Phase 3 Query Intelligence Evaluation Report",
        "",
        "## 1. Benchmark Summary",
        "",
        f"- **Independent Synthetic Cases Evaluated:** `{syn['total_cases']}`",
        f"- **Cases Passing All Checks:** `{syn['cases_passing_all_checks']} / {syn['total_cases']}` (`{syn['case_pass_rate'] * 100:.2f}%`)",
        f"- **Attribute Registry Keys:** `{report['registries']['attribute_registry_count']}`",
        f"- **Policy Topic Entries:** `{report['registries']['policy_topics']['total_topics']}` (covering `{report['registries']['policy_topics']['covered_subsections']} / 30` official subsections)",
        "",
        "## 2. Core Phase 3 Metrics",
        "",
        "| # | Metric | Score | Numerator / Details |",
        "|---|--------|-------|---------------------|",
        f"| 1 | Intent classification accuracy | `{m['1_intent_classification_accuracy']['accuracy'] * 100:.2f}%` | `{m['1_intent_classification_accuracy']['correct']} / {m['1_intent_classification_accuracy']['denominator']}` (secondary inclusion: `{m['1_intent_classification_accuracy']['secondary_intent_inclusion_accuracy'] * 100:.2f}%` on `{m['1_intent_classification_accuracy']['secondary_intent_denominator']}`) |",
        f"| 2 | Intent macro F1 | `{m['2_intent_macro_f1']['macro_f1']:.4f}` | Across `{m['2_intent_macro_f1']['evaluated_intent_classes']}` intent classes |",
        f"| 3 | Requested fact extraction (P / R / F1) | `P={m['3_requested_fact_extraction']['precision']:.4f}`, `R={m['3_requested_fact_extraction']['recall']:.4f}`, `F1={m['3_requested_fact_extraction']['f1']:.4f}` | Exact case match: `{m['3_requested_fact_extraction']['exact_case_accuracy'] * 100:.2f}%` (`{m['3_requested_fact_extraction']['evaluated_cases']}` cases) |",
        f"| 4 | Attribute mapping accuracy | `{m['4_attribute_mapping_accuracy']['item_accuracy'] * 100:.2f}%` | `{m['4_attribute_mapping_accuracy']['item_hits']} / {m['4_attribute_mapping_accuracy']['item_denominator']}` items (`{m['4_attribute_mapping_accuracy']['case_accuracy'] * 100:.2f}%` case-level) |",
        f"| 5 | Numeric extraction accuracy | `{m['5_numeric_extraction_accuracy']['item_accuracy'] * 100:.2f}%` | `{m['5_numeric_extraction_accuracy']['item_hits']} / {m['5_numeric_extraction_accuracy']['item_denominator']}` items (`{m['5_numeric_extraction_accuracy']['case_accuracy'] * 100:.2f}%` case-level) |",
        f"| 6 | Budget operator accuracy | `{m['6_budget_operator_accuracy']['accuracy'] * 100:.2f}%` | `{m['6_budget_operator_accuracy']['correct']} / {m['6_budget_operator_accuracy']['denominator']}` (strict `<`/`>` vs inclusive `<=`/`>=`/`between` + model-number guards) |",
        f"| 7 | Negation & exclusion accuracy | `{m['7_negation_accuracy']['accuracy'] * 100:.2f}%` | `{m['7_negation_accuracy']['correct']} / {m['7_negation_accuracy']['denominator']}` |",
        f"| 8 | Entity resolution accuracy | `{m['8_entity_resolution_accuracy']['item_accuracy'] * 100:.2f}%` | `{m['8_entity_resolution_accuracy']['item_hits']} / {m['8_entity_resolution_accuracy']['item_denominator']}` entities (`{m['8_entity_resolution_accuracy']['case_accuracy'] * 100:.2f}%` case-level) |",
        f"| 9 | Comparison target accuracy | `{m['9_comparison_target_accuracy']['accuracy'] * 100:.2f}%` | `{m['9_comparison_target_accuracy']['correct']} / {m['9_comparison_target_accuracy']['denominator']}` |",
        f"| 10 | Superlative detection accuracy | `{m['10_superlative_detection_accuracy']['accuracy'] * 100:.2f}%` | `{m['10_superlative_detection_accuracy']['correct']} / {m['10_superlative_detection_accuracy']['denominator']}` |",
        f"| 11 | Policy topic accuracy | `{m['11_policy_topic_accuracy']['accuracy'] * 100:.2f}%` | `{m['11_policy_topic_accuracy']['correct']} / {m['11_policy_topic_accuracy']['denominator']}` |",
        f"| 12 | Context reference detection | `Acc={m['12_context_reference_detection']['accuracy'] * 100:.2f}%`, `F1={m['12_context_reference_detection']['f1']:.4f}` | `P={m['12_context_reference_detection']['precision']:.4f}`, `R={m['12_context_reference_detection']['recall']:.4f}` |",
        f"| 13 | Unsupported request detection | `Acc={m['13_unsupported_request_detection']['accuracy'] * 100:.2f}%`, `F1={m['13_unsupported_request_detection']['f1']:.4f}` | `P={m['13_unsupported_request_detection']['precision']:.4f}`, `R={m['13_unsupported_request_detection']['recall']:.4f}`, reason acc: `{m['13_unsupported_request_detection']['reason_code_accuracy'] * 100:.2f}%` |",
        f"| 14 | Parsing latency (warm) | `mean={lat['mean_ms']:.3f} ms`, `P50={lat['median_p50_ms']:.3f} ms`, `P95={lat['p95_ms']:.3f} ms` | `min={lat['min_ms']:.3f} ms`, `max={lat['max_ms']:.3f} ms` |",
        "",
        "## 3. Separate Parsing vs Retrieval Latency (`IntelligenceService.analyze`)",
        "",
        f"- **Stratified Sample Size:** `{split['sample_size']}` queries",
        f"- **Query Parsing Latency:** mean `{split['mean_parsing_ms']:.3f} ms` | P95 `{split['p95_parsing_ms']:.3f} ms`",
        f"- **Hybrid Retrieval Latency:** mean `{split['mean_retrieval_ms']:.3f} ms` | P95 `{split['p95_retrieval_ms']:.3f} ms`",
        f"- **End-to-End Analyze Latency:** mean `{split['mean_total_ms']:.3f} ms` | P95 `{split['p95_total_ms']:.3f} ms`",
        "",
        "## 4. Per-Intent Precision / Recall / F1",
        "",
        "| Intent | Support | Precision | Recall | F1 |",
        "|--------|---------|-----------|--------|----|",
    ]
    for icls, im in sorted(m["2_intent_macro_f1"]["per_intent"].items()):
        lines.append(
            f"| `{icls}` | `{im['support']}` | `{im['precision']:.4f}` | `{im['recall']:.4f}` | `{im['f1']:.4f}` |"
        )

    lines.extend(
        [
            "",
            "## 5. Category Breakdown",
            "",
            "| Category Tag | Passed / Total | Pass Rate |",
            "|--------------|----------------|-----------|",
        ]
    )
    for ctag, stats in syn["category_breakdown"].items():
        rate = _safe_div(stats["all_checks_passed"], stats["total"]) * 100.0
        lines.append(f"| `{ctag}` | `{stats['all_checks_passed']} / {stats['total']}` | `{rate:.2f}%` |")

    lines.extend(["", "## 6. Observed Discrepancies / Remaining Edge Cases", ""])
    if not syn["failures"]:
        lines.append("- Zero discrepancies observed across the independent synthetic evaluation suite.")
    else:
        for f in syn["failures"][:25]:
            lines.append(f"- `{f['case_id']}` (`{f['category_tag']}`): `{f['query']}` -> `{'; '.join(f['issues'])}`")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Phase 3 Query Intelligence pipeline.")
    parser.add_argument(
        "--cases",
        type=Path,
        default=FULL_CODE_DIR / "evaluation" / "intelligence_cases.jsonl",
        help="Path to independently reviewed synthetic intelligence cases JSONL.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=FULL_CODE_DIR / "storage" / "realitycheck.db",
        help="Path to authoritative SQLite database.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=FULL_CODE_DIR / "evaluation" / "reports" / "intelligence_evaluation.json",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=FULL_CODE_DIR / "evaluation" / "reports" / "intelligence_evaluation.md",
    )
    args = parser.parse_args()

    cases: list[dict[str, Any]] = []
    with args.cases.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                cases.append(json.loads(line))

    intel_svc = IntelligenceService(
        db_path=args.db,
        indexes_dir=FULL_CODE_DIR / "storage" / "indexes",
        models_dir=FULL_CODE_DIR / "models",
    )
    planner = intel_svc.planner
    attr_reg = get_cached_attribute_registry(args.db)
    pol_reg = PolicyTopicRegistry()

    syn_results = evaluate_synthetic_cases(planner, cases)
    # Stratified sample (every 6th query across all 18 categories = 30 queries) for end-to-end analyze latency split
    sample_queries = [c["query"] for idx, c in enumerate(cases) if idx % 6 == 0]
    analyze_split = measure_analyze_split_latency(intel_svc, sample_queries)

    full_report = {
        "benchmark_version": "phase3_v1",
        "registries": {
            "attribute_registry_count": attr_reg.stats()["total_attribute_keys"],
            "attribute_registry_stats": attr_reg.stats(),
            "policy_topics": pol_reg.stats(),
            "lexicon": intel_svc.retrieval_service.product_engine.lexicon.stats(),
        },
        "synthetic_benchmark": syn_results,
        "end_to_end_analyze_latency": analyze_split,
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8")
    args.out_md.write_text(render_markdown_report(full_report), encoding="utf-8")

    print(f"Evaluated {syn_results['total_cases']} independent synthetic cases.")
    print(f"Case pass rate: {syn_results['cases_passing_all_checks']}/{syn_results['total_cases']} ({syn_results['case_pass_rate']*100:.2f}%)")
    for k, v in syn_results["metrics"].items():
        print(f"  {k}: {v}")
    if syn_results["failures"]:
        print(f"\nFailures ({len(syn_results['failures'])}):")
        for f in syn_results["failures"]:
            print(f"  [{f['case_id']}] {f['query']!r} -> {f['issues']}")


if __name__ == "__main__":
    main()
