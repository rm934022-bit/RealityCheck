from __future__ import annotations

import json
import math
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.core.config import ROOT_DIR, get_settings
from backend.app.db.database import get_connection, utc_now_iso
from backend.app.db.schemas import ChatRequest
from backend.app.pipeline import ShoppingAssistantPipeline


DEFAULT_SUITE_PATH = ROOT_DIR / "evaluation" / "dev_test_cases.json"


def load_test_cases(suite_path: Optional[Path] = None) -> Dict[str, Any]:
    path = suite_path or DEFAULT_SUITE_PATH
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def run_evaluation_suite(
    pipeline: ShoppingAssistantPipeline,
    suite_path: Optional[Path] = None,
) -> Dict[str, Any]:
    suite = load_test_cases(suite_path)
    cases = suite.get("cases", [])
    started_at = utc_now_iso()
    run_id = f"eval-{uuid.uuid4().hex[:10]}"

    results: List[Dict[str, Any]] = []
    latencies: List[float] = []
    total_in_tokens = 0
    total_out_tokens = 0
    total_cost: Optional[float] = 0.0
    model_names: set[str] = set()

    grounded_passes = 0
    refusal_expected = 0
    refusal_matched = 0
    clarification_expected = 0
    clarification_matched = 0
    price_checked = 0
    price_verified = 0
    policy_expected = 0
    policy_cited = 0

    for case in cases:
        conv_id: Optional[str] = None
        last_resp = None
        case_latencies: List[float] = []
        case_in = 0
        case_out = 0

        for turn in case["turns"]:
            req = ChatRequest(message=turn, conversation_id=conv_id)
            resp = pipeline.handle_chat(req, persist=False)
            conv_id = resp.conversation_id
            last_resp = resp
            case_latencies.append(resp.telemetry.latency_ms)
            case_in += resp.telemetry.input_tokens
            case_out += resp.telemetry.output_tokens
            model_names.add(resp.telemetry.model_name)
            if resp.telemetry.estimated_cost_usd is None:
                total_cost = None
            elif total_cost is not None:
                total_cost += resp.telemetry.estimated_cost_usd

        assert last_resp is not None
        latencies.extend(case_latencies)
        total_in_tokens += case_in
        total_out_tokens += case_out

        # Evaluate groundedness
        grounded_ok = last_resp.verification.passed
        if grounded_ok:
            grounded_passes += 1

        # Evaluate expected response_type
        exp_type = case["expected_response_type"]
        actual_type = last_resp.response_type
        type_ok = actual_type == exp_type

        if exp_type == "refusal":
            refusal_expected += 1
            if actual_type == "refusal":
                refusal_matched += 1
        elif exp_type == "clarification":
            clarification_expected += 1
            if actual_type == "clarification":
                clarification_matched += 1

        # Evaluate expected product IDs subset
        actual_pids = [p.product_id for p in last_resp.products]
        exp_pids = case.get("expected_product_ids") or []
        pids_ok = all(pid in actual_pids for pid in exp_pids) if exp_pids else True

        # Evaluate exact price verification
        exp_price = case.get("expected_price_inr")
        price_ok = True
        if exp_price is not None:
            price_checked += 1
            if last_resp.products and any(abs(p.verified_price_inr - float(exp_price)) < 0.01 for p in last_resp.products):
                price_verified += 1
            else:
                price_ok = False
        elif last_resp.products:
            # Verify all returned products pass verifier price check
            price_checked += 1
            if last_resp.verification.passed:
                price_verified += 1
            else:
                price_ok = False

        # Evaluate policy citation coverage
        exp_pol_prefix = case.get("expected_policy_prefix")
        pol_ok = True
        if exp_pol_prefix:
            policy_expected += 1
            cited_sids = [pol.section_id for pol in last_resp.policies]
            if any(sid.startswith(exp_pol_prefix) for sid in cited_sids):
                policy_cited += 1
            else:
                pol_ok = False

        passed_case = grounded_ok and type_ok and pids_ok and price_ok and pol_ok
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "turns": case["turns"],
                "description": case.get("description", ""),
                "expected_response_type": exp_type,
                "actual_response_type": actual_type,
                "expected_product_ids": exp_pids,
                "actual_product_ids": actual_pids,
                "cited_policies": [pol.section_id for pol in last_resp.policies],
                "verification_passed": last_resp.verification.passed,
                "actual_answer_preview": last_resp.answer_text[:280],
                "passed": passed_case,
                "latency_ms": round(sum(case_latencies), 3),
                "input_tokens": case_in,
                "output_tokens": case_out,
            }
        )

    total_cases = len(cases)
    sorted_lat = sorted(latencies)
    p95_idx = min(len(sorted_lat) - 1, max(0, math.ceil(0.95 * len(sorted_lat)) - 1)) if sorted_lat else 0

    metrics: Dict[str, Any] = {
        "total_cases": total_cases,
        "cases_passed": sum(1 for r in results if r["passed"]),
        "groundedness": round(grounded_passes / total_cases, 4) if total_cases else None,
        "answer_helpfulness": None,  # Explicitly "Not evaluated" unless external judge rubric is run
        "refusal_accuracy": round(refusal_matched / refusal_expected, 4) if refusal_expected else None,
        "clarification_accuracy": round(clarification_matched / clarification_expected, 4) if clarification_expected else None,
        "price_verification": round(price_verified / price_checked, 4) if price_checked else None,
        "citation_coverage": round(policy_cited / policy_expected, 4) if policy_expected else None,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "p95_latency_ms": round(sorted_lat[p95_idx], 3) if sorted_lat else None,
        "total_input_tokens": total_in_tokens,
        "total_output_tokens": total_out_tokens,
        "estimated_cost_usd": round(total_cost, 6) if total_cost is not None else None,
    }

    completed_at = utc_now_iso()
    dataset_label = suite.get("suite_label", "CUSTOM_SUITE")
    model_name = ", ".join(sorted(model_names)) or get_settings().llm_adapter

    with get_connection(pipeline.retriever.db_path) as conn:
        conn.execute(
            """
            INSERT INTO eval_runs (
                run_id, dataset_label, model_name, started_at, completed_at, metrics_json, results_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                dataset_label,
                model_name,
                started_at,
                completed_at,
                json.dumps(metrics),
                json.dumps(results),
            ),
        )

    return {
        "run_id": run_id,
        "suite_label": dataset_label,
        "is_official": bool(suite.get("is_official", False)),
        "notice": suite.get("notice", ""),
        "model_name": model_name,
        "started_at": started_at,
        "completed_at": completed_at,
        "metrics": metrics,
        "results": results,
    }


def get_latest_eval_run(db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM eval_runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    suite = load_test_cases()
    return {
        "run_id": row["run_id"],
        "suite_label": row["dataset_label"],
        "is_official": bool(suite.get("is_official", False)),
        "notice": suite.get("notice", ""),
        "model_name": row["model_name"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metrics": json.loads(row["metrics_json"]),
        "results": json.loads(row["results_json"]),
    }
