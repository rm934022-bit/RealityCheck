#!/usr/bin/env python3
"""Official JSONL Schema Validator & Independent Submission Integrity Auditor (Sections 11 & 12)."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
EVAL_DIR = FULL_CODE_ROOT / "evaluation"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from app.core.config import MAX_CITED_PRODUCTS  # noqa: E402
from app.schemas.submission import SubmissionRecord  # noqa: E402
from factual_oracle import IndependentFactualOracle  # noqa: E402

REQUIRED_KEYS = {
    "question_id",
    "action",
    "answer_text",
    "cited_product_ids",
    "cited_policy_sections",
    "stated_prices",
    "latency_ms",
    "tokens_in",
    "tokens_out",
}
ALLOWED_KEYS = REQUIRED_KEYS | {"stated_facts"}


def _contains_nan(obj: Any) -> bool:
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if isinstance(obj, dict):
        return any(_contains_nan(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_contains_nan(v) for v in obj)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate and audit R3 submission JSONL.")
    ap.add_argument("--submission", type=Path, required=True)
    ap.add_argument("--questions", type=Path, required=True)
    ap.add_argument("--db-path", type=Path, default=FULL_CODE_ROOT / "storage" / "realitycheck.db")
    ap.add_argument("--policy-md", type=Path, default=FULL_CODE_ROOT / "data" / "policy.md")
    ap.add_argument("--out-report", type=Path, default=None)
    args = ap.parse_args()

    # Load question order & conversation map from official CSV
    expected_ids: list[str] = []
    conv_queries_by_qid: dict[str, list[str]] = {}
    conv_hist: dict[str, list[str]] = {}
    with args.questions.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = sorted(reader, key=lambda r: (r["conversation_id"], int(r["turn"])))
        for r in rows:
            cid = r["conversation_id"]
            conv_hist.setdefault(cid, []).append(r["question_text"])
            conv_queries_by_qid[r["question_id"]] = list(conv_hist[cid])
    with args.questions.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            expected_ids.append(r["question_id"])

    oracle = IndependentFactualOracle(db_path=args.db_path, policy_md_path=args.policy_md)

    raw_lines = [l for l in args.submission.read_text(encoding="utf-8").splitlines() if l.strip()]
    schema_errors: list[str] = []
    audit_errors: list[str] = []
    seen_qids: list[str] = []
    action_counts = {"answer": 0, "clarify": 0, "refuse": 0}
    latencies: list[float] = []
    tokens_in_total = 0
    tokens_out_total = 0
    hallucinated_prices = 0
    invalid_citations = 0

    for idx, line in enumerate(raw_lines, start=1):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            schema_errors.append(f"Line {idx}: invalid JSON ({exc})")
            continue

        if _contains_nan(obj):
            schema_errors.append(f"Line {idx}: contains NaN or Inf")
            continue

        missing = REQUIRED_KEYS - set(obj.keys())
        extra = set(obj.keys()) - ALLOWED_KEYS
        if missing:
            schema_errors.append(f"Line {idx}: missing keys {sorted(missing)}")
        if extra:
            schema_errors.append(f"Line {idx}: unsupported diagnostic/extra keys {sorted(extra)}")

        try:
            rec = SubmissionRecord.model_validate(obj)
        except Exception as exc:
            schema_errors.append(f"Line {idx}: schema validation error ({exc})")
            continue

        seen_qids.append(rec.question_id)
        action_counts[rec.action.value] += 1
        latencies.append(float(rec.latency_ms))
        tokens_in_total += int(rec.tokens_in)
        tokens_out_total += int(rec.tokens_out)

        if len(rec.cited_product_ids) > MAX_CITED_PRODUCTS:
            schema_errors.append(f"{rec.question_id}: exceeds MAX_CITED_PRODUCTS={MAX_CITED_PRODUCTS}")

        audit = oracle.audit(
            record=obj,
            expected=None,
            conversation_queries=conv_queries_by_qid.get(rec.question_id, []),
        )
        hallucinated_prices += audit.hallucinated_prices
        invalid_citations += audit.invalid_product_citations + audit.invalid_policy_citations
        if not audit.passed:
            audit_errors.append(f"{rec.question_id}: {'; '.join(audit.errors)}")

    # Check exact 150-question set & uniqueness
    if len(raw_lines) != len(expected_ids):
        schema_errors.append(f"Line count {len(raw_lines)} != expected {len(expected_ids)}")
    if len(seen_qids) != len(set(seen_qids)):
        schema_errors.append("Duplicate question_id(s) detected")
    if set(seen_qids) != set(expected_ids):
        missing_q = set(expected_ids) - set(seen_qids)
        extra_q = set(seen_qids) - set(expected_ids)
        schema_errors.append(f"Question ID mismatch: missing={len(missing_q)}, extra={len(extra_q)}")

    sorted_lat = sorted(latencies) if latencies else [0.0]
    summary = {
        "submission_file": str(args.submission),
        "total_predictions": len(raw_lines),
        "expected_questions": len(expected_ids),
        "schema_valid": len(schema_errors) == 0,
        "schema_errors": schema_errors,
        "independent_integrity_passed": len(audit_errors) == 0,
        "audit_errors": audit_errors,
        "hallucinated_prices": hallucinated_prices,
        "invalid_citations": invalid_citations,
        "action_distribution": action_counts,
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": round(sorted_lat[int(0.95 * (len(sorted_lat) - 1))], 2),
        "tokens_in_total": tokens_in_total,
        "tokens_out_total": tokens_out_total,
    }

    if args.out_report is not None:
        args.out_report.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(
        f"Predictions: {summary['total_predictions']}/{summary['expected_questions']} | "
        f"Schema valid: {summary['schema_valid']} | Integrity passed: {summary['independent_integrity_passed']} | "
        f"Hallucinated prices: {hallucinated_prices} | Invalid citations: {invalid_citations} | "
        f"Actions: {action_counts} | Mean/P95 Latency: {summary['mean_latency_ms']}/{summary['p95_latency_ms']} ms | "
        f"Tokens: {tokens_in_total}/{tokens_out_total}"
    )
    return 0 if (summary["schema_valid"] and summary["independent_integrity_passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
