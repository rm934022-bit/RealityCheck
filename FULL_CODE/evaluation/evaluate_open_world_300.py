"""Independent Open-World Evaluation Suite (306 cases / 354 turns + Dynamic Mutation + Backend Failure)."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT / "evaluation") not in sys.path:
    sys.path.insert(0, str(ROOT / "evaluation"))

from app.core.config import get_settings
from app.retrieval.constraints import ConstraintEvaluator
from app.services.shopping_assistant import ShoppingAssistantService
from app.verification.contracts import VerificationStatus
from factual_oracle import IndependentFactualOracle


def _check_turn_expectations(
    *,
    turn_spec: dict[str, Any],
    res: Any,
    oracle: IndependentFactualOracle,
    conv_queries: list[str],
    db_products: dict[str, dict[str, Any]],
) -> tuple[bool, list[str], bool]:
    """Verify action, independent oracle grounding, subcategory relevance, policy, and constraints.

    Returns (passed, errors, unsupported_verified_badge).
    """
    errors: list[str] = []
    rec = res.response.model_dump()
    ver = res.diagnostics.verification
    is_verified_badge = ver.release_status == VerificationStatus.VERIFIED

    # 1. Independent Oracle grounding check (allowing queried non-existent SKU string inside REFUSE text)
    oracle_res = oracle.audit(record=rec, conversation_queries=conv_queries)
    filtered_oracle_errs = [
        e
        for e in oracle_res.errors
        if not (rec["action"] == "refuse" and e.startswith("Fake SKU token in answer_text:"))
    ]
    errors.extend(filtered_oracle_errs)

    # 2. Expected action check
    exp_actions = turn_spec.get("expected_action") or []
    if exp_actions and rec["action"] not in exp_actions:
        errors.append(f"action={rec['action']!r} not in expected={exp_actions!r}")

    # 3. Subcategory relevance check
    exp_sub = turn_spec.get("expected_sub_category")
    exp_subs_any = turn_spec.get("expected_sub_categories_any")
    if rec["action"] == "answer" and (exp_sub or exp_subs_any):
        if not rec["cited_product_ids"]:
            errors.append("Expected product recommendations/citations but cited_product_ids is empty.")
        else:
            allowed = {exp_sub} if exp_sub else set(exp_subs_any or [])
            for pid in rec["cited_product_ids"]:
                prod = db_products.get(pid)
                if prod is None or prod["sub_category"] not in allowed:
                    got_sc = prod["sub_category"] if prod else "unknown"
                    errors.append(f"Off-category product {pid} ({got_sc!r} not in {sorted(allowed)!r})")

    # 4. Policy section check
    exp_pols = turn_spec.get("expected_policy_any")
    if exp_pols and rec["action"] == "answer":
        if not set(rec["cited_policy_sections"]) & set(exp_pols):
            errors.append(f"Expected policy section in {exp_pols!r}, got {rec['cited_policy_sections']!r}")

    # 5. Mandatory constraint satisfaction check against independent SQLite dict
    cons = turn_spec.get("constraints") or {}
    if cons and rec["action"] == "answer" and rec["cited_product_ids"]:
        for pid in rec["cited_product_ids"]:
            p = db_products.get(pid)
            if p is None:
                continue
            attrs = p["attributes"]
            if "max_price" in cons and p["price_inr"] > cons["max_price"]:
                errors.append(f"{pid} price ₹{p['price_inr']} exceeds max ₹{cons['max_price']}")
            if "min_price" in cons and p["price_inr"] < cons["min_price"]:
                errors.append(f"{pid} price ₹{p['price_inr']} below min ₹{cons['min_price']}")
            if cons.get("orderable_only") and p["stock_status"] not in ("in_stock", "low_stock"):
                errors.append(f"{pid} stock_status={p['stock_status']!r} violates orderable_only")
            if "colour" in cons and str(attrs.get("colour", "")).lower() != str(cons["colour"]).lower():
                errors.append(f"{pid} colour={attrs.get('colour')!r} != {cons['colour']!r}")
            if "material" in cons:
                mat_vals = {
                    str(attrs.get(k, "")).lower()
                    for k in ("material", "upper_material", "sole_material", "blade_material", "handle_material")
                }
                if str(cons["material"]).lower() not in mat_vals:
                    errors.append(f"{pid} missing material {cons['material']!r}")
            if "gender" in cons and str(attrs.get("gender", "")).lower() != str(cons["gender"]).lower():
                errors.append(f"{pid} gender={attrs.get('gender')!r} != {cons['gender']!r}")
            if "bed_size" in cons and str(attrs.get("bed_size", "")).lower() != str(cons["bed_size"]).lower():
                errors.append(f"{pid} bed_size={attrs.get('bed_size')!r} != {cons['bed_size']!r}")
            if "spf" in cons and attrs.get("spf") != cons["spf"]:
                errors.append(f"{pid} spf={attrs.get('spf')!r} != {cons['spf']!r}")
            for bool_k in ("paraben_free", "dishwasher_safe", "noise_cancellation", "water_resistant"):
                if bool_k in cons and attrs.get(bool_k) is not cons[bool_k]:
                    errors.append(f"{pid} {bool_k}={attrs.get(bool_k)!r} != {cons[bool_k]!r}")
            if "fits_laptop_upto_in_gte" in cons:
                fv = attrs.get("fits_laptop_upto_in")
                if fv is None or float(fv) < float(cons["fits_laptop_upto_in_gte"]):
                    errors.append(f"{pid} fits_laptop_upto_in={fv!r} < {cons['fits_laptop_upto_in_gte']}")

    passed = len(errors) == 0
    unsupported_verified = (not passed) and is_verified_badge
    return passed, errors, unsupported_verified


def _run_dynamic_mutation_check(settings: Any) -> dict[str, Any]:
    """Verify responses track real SQLite changes + rebuilt indexes without stale/hardcoded values."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        db_copy = tmp / "mut.db"
        idx_copy = tmp / "indexes"
        shutil.copy2(settings.db_path, db_copy)
        shutil.copytree(settings.indexes_dir, idx_copy)

        conn = sqlite3.connect(str(db_copy))
        try:
            conn.execute(
                "UPDATE products SET price_inr=777, stock_status='out_of_stock' WHERE product_id='SKU-BRYRE060'"
            )
            conn.execute("DELETE FROM products WHERE product_id='SKU-ONJO0PC7'")
            conn.execute(
                """
                INSERT INTO products (
                    product_id, title, title_lower, brand, brand_lower, product_line, product_line_lower,
                    base_product_line, base_product_line_lower, category, category_lower, sub_category,
                    sub_category_lower, description, attributes_json, price_inr, mrp_inr, discount_inr,
                    stock_status, rating, review_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "SKU-OW999999",
                    "Wavefin AquaTest Travel Bottle 1 L - Blue",
                    "wavefin aquatest travel bottle 1 l - blue",
                    "Wavefin",
                    "wavefin",
                    "AquaTest",
                    "aquatest",
                    "AquaTest",
                    "aquatest",
                    "Home & Kitchen",
                    "home & kitchen",
                    "Water Bottles",
                    "water bottles",
                    "Synthetic isolated mutation bottle.",
                    '{"capacity_l": 1.0, "material": "stainless steel", "colour": "blue"}',
                    1499,
                    1999,
                    500,
                    "in_stock",
                    4.9,
                    12,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        from scripts.build_search_indexes import main as rebuild_idx_main

        rebuild_idx_main(
            [
                "--db-path",
                str(db_copy),
                "--indexes-dir",
                str(idx_copy),
                "--models-dir",
                str(settings.models_dir),
                "--force",
            ]
        )
        svc = ShoppingAssistantService(
            db_path=db_copy,
            conversations_db_path=tmp / "conv.db",
            indexes_dir=idx_copy,
            models_dir=settings.models_dir,
        )
        svc.warmup()
        r_upd = svc.handle_turn(user_query="What is the price and stock of SKU-BRYRE060?", conversation_id="DYN-1")
        r_del = svc.handle_turn(user_query="What is the price of SKU-ONJO0PC7?", conversation_id="DYN-2")
        r_ins = svc.handle_turn(user_query="What is the price of SKU-OW999999?", conversation_id="DYN-3")

        updated_ok = (
            r_upd.response.action.value == "answer"
            and r_upd.response.stated_prices[0].price_inr == 777
            and any(f.field == "stock_status" and f.value == "out_of_stock" for f in r_upd.response.stated_facts)
        )
        deleted_ok = r_del.response.action.value == "refuse"
        inserted_ok = (
            r_ins.response.action.value == "answer"
            and r_ins.response.stated_prices[0].price_inr == 1499
        )
        return {
            "passed": bool(updated_ok and deleted_ok and inserted_ok),
            "updated_price_and_stock_ok": updated_ok,
            "deleted_sku_refused_ok": deleted_ok,
            "inserted_sku_answered_ok": inserted_ok,
        }


def _run_backend_failure_check(settings: Any) -> dict[str, Any]:
    """Verify honest RETRIEVAL_UNAVAILABLE refusal when retrieval layer fails."""
    with tempfile.TemporaryDirectory() as td:
        svc = ShoppingAssistantService(
            db_path=settings.db_path,
            conversations_db_path=Path(td) / "conv.db",
            indexes_dir=settings.indexes_dir,
            models_dir=settings.models_dir,
        )
        svc.warmup()

        orig_exec = svc._execute_retrieval

        def _boom(**kwargs: Any) -> Any:
            raise RuntimeError("Simulated retrieval outage")

        svc._execute_retrieval = _boom  # type: ignore[method-assign]
        try:
            res = svc.handle_turn(user_query="Show wireless earbuds under 1500", conversation_id="FAIL-1")
        finally:
            svc._execute_retrieval = orig_exec  # type: ignore[method-assign]

        return {
            "passed": (
                res.response.action.value == "refuse"
                and res.diagnostics.reason_code.value == "RETRIEVAL_UNAVAILABLE"
                and not res.response.cited_product_ids
                and not res.response.stated_prices
            ),
            "action": res.response.action.value,
            "reason_code": res.diagnostics.reason_code.value,
        }


def main() -> None:
    settings = get_settings()
    cases_path = ROOT / "evaluation" / "open_world_300_cases.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    oracle = IndependentFactualOracle(db_path=settings.db_path, policy_md_path=ROOT / "data" / "policy.md")
    t_start = time.perf_counter()

    with tempfile.TemporaryDirectory() as td:
        svc = ShoppingAssistantService(
            db_path=settings.db_path,
            conversations_db_path=Path(td) / "ow_conv.db",
            indexes_dir=settings.indexes_dir,
            models_dir=settings.models_dir,
            enable_optional_llm=False,
        )
        svc.warmup()

        total_cases = len(cases)
        passed_cases = 0
        total_turns = 0
        passed_turns = 0
        unsupported_verified_count = 0
        answerable_total = 0
        answerable_passed = 0

        split_stats: dict[str, dict[str, int]] = {}
        bucket_stats: dict[str, dict[str, int]] = {}
        failures: list[dict[str, Any]] = []

        for case in cases:
            cid = case["case_id"]
            split = case["split"]
            bkt = case["bucket"]
            split_stats.setdefault(split, {"cases_total": 0, "cases_passed": 0, "turns_total": 0, "turns_passed": 0})
            bucket_stats.setdefault(bkt, {"cases_total": 0, "cases_passed": 0, "turns_total": 0, "turns_passed": 0})
            split_stats[split]["cases_total"] += 1
            bucket_stats[bkt]["cases_total"] += 1

            conv_all_ok = True
            conv_queries: list[str] = []
            for t_idx, t_spec in enumerate(case["turns"], start=1):
                total_turns += 1
                split_stats[split]["turns_total"] += 1
                bucket_stats[bkt]["turns_total"] += 1
                conv_queries.append(t_spec["query"])

                res = svc.handle_turn(
                    user_query=t_spec["query"],
                    conversation_id=cid,
                    turn=t_idx,
                )
                ok, errs, unsup_ver = _check_turn_expectations(
                    turn_spec=t_spec,
                    res=res,
                    oracle=oracle,
                    conv_queries=conv_queries,
                    db_products=oracle.products,
                )
                is_answerable = "answer" in (t_spec.get("expected_action") or [])
                if is_answerable:
                    answerable_total += 1
                    if ok:
                        answerable_passed += 1

                if ok:
                    passed_turns += 1
                    split_stats[split]["turns_passed"] += 1
                    bucket_stats[bkt]["turns_passed"] += 1
                else:
                    conv_all_ok = False
                    if unsup_ver:
                        unsupported_verified_count += 1
                    failures.append(
                        {
                            "case_id": cid,
                            "split": split,
                            "bucket": bkt,
                            "turn": t_idx,
                            "query": t_spec["query"],
                            "got_action": res.response.action.value,
                            "ver_status": res.diagnostics.verification.release_status.value,
                            "reason_code": res.diagnostics.reason_code.value,
                            "errors": errs,
                        }
                    )

            if conv_all_ok:
                passed_cases += 1
                split_stats[split]["cases_passed"] += 1
                bucket_stats[bkt]["cases_passed"] += 1

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    dyn_check = _run_dynamic_mutation_check(settings)
    fail_check = _run_backend_failure_check(settings)

    elapsed_s = round(time.perf_counter() - t_start, 2)
    report = {
        "total_cases": total_cases,
        "passed_cases": passed_cases,
        "case_pass_rate": round(passed_cases / max(1, total_cases), 4),
        "total_turns": total_turns,
        "passed_turns": passed_turns,
        "turn_pass_rate": round(passed_turns / max(1, total_turns), 4),
        "answerable_turns_total": answerable_total,
        "answerable_turns_passed": answerable_passed,
        "answerable_pass_rate": round(answerable_passed / max(1, answerable_total), 4),
        "unsupported_verified_claims": unsupported_verified_count,
        "split_breakdown": split_stats,
        "bucket_breakdown": bucket_stats,
        "dynamic_catalogue_mutation_check": dyn_check,
        "backend_failure_recovery_check": fail_check,
        "elapsed_seconds": elapsed_s,
        "failures": failures,
    }
    out_file = ROOT / "evaluation" / "reports" / "open_world_300_report.json"
    out_file.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"Open-World Suite: Cases {passed_cases}/{total_cases} ({report['case_pass_rate']*100:.2f}%) | "
        f"Turns {passed_turns}/{total_turns} ({report['turn_pass_rate']*100:.2f}%) | "
        f"Answerable {answerable_passed}/{answerable_total} ({report['answerable_pass_rate']*100:.2f}%) | "
        f"Unsupported VERIFIED: {unsupported_verified_count}"
    )
    for sp, st in split_stats.items():
        print(f"  Split [{sp}]: cases {st['cases_passed']}/{st['cases_total']} | turns {st['turns_passed']}/{st['turns_total']}")
    print("  Dynamic Mutation:", dyn_check)
    print("  Backend Failure Recovery:", fail_check)
    print(f"Report -> {out_file}")


if __name__ == "__main__":
    main()
