#!/usr/bin/env python3
"""RealityCheck 2.0 — Phase 2 Retrieval Evaluation & 7-Way Ablation Study.

NOTE: Evaluation-only module. Reads data/questions_dev_truth.jsonl strictly for retrieval
diagnostics and ablation benchmarking. Production retrieval modules never import this file.
Metrics reported here are retrieval diagnostics, NOT the official evaluate.py primary score.

Usage (from FULL_CODE/):
    python evaluation/evaluate_retrieval.py [--out-dir evaluation/reports]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.retrieval import RetrievalService  # noqa: E402
from app.retrieval.contracts import PolicyRetrievalQuery, RetrievalQuery  # noqa: E402


def _load_baseline_module():
    b_path = FULL_CODE_ROOT / "baseline" / "baseline.py"
    spec = importlib.util.spec_from_file_location("official_baseline", b_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_dev_truth(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Sort chronologically within each conversation_id
    by_conv: dict[str, list[dict[str, Any]]] = defaultdict(list)
    conv_order: list[str] = []
    for r in rows:
        cid = r["conversation_id"]
        if cid not in by_conv:
            conv_order.append(cid)
        by_conv[cid].append(r)
    ordered: list[dict[str, Any]] = []
    for cid in conv_order:
        turns = sorted(by_conv[cid], key=lambda x: int(x["turn"]))
        history: list[str] = []
        for t in turns:
            t_copy = dict(t)
            t_copy["contextual_query"] = " ".join(history + [t["question_text"]]) if history else t["question_text"]
            history.append(t["question_text"])
            ordered.append(t_copy)
    return ordered


def _reciprocal_rank(ranked_ids: list[str], gold_set: set[str]) -> float:
    for idx, iid in enumerate(ranked_ids, start=1):
        if iid in gold_set:
            return 1.0 / idx
    return 0.0


def _hit_at_k(ranked_ids: list[str], gold_set: set[str], k: int) -> float:
    return 1.0 if any(iid in gold_set for iid in ranked_ids[:k]) else 0.0


def _recall_at_k(ranked_ids: list[str], gold_set: set[str], k: int, *, cap_denom_at_k: bool = True) -> float:
    if not gold_set:
        return 0.0
    hits = sum(1 for iid in dict.fromkeys(ranked_ids[:k]) if iid in gold_set)
    denom = min(len(gold_set), k) if cap_denom_at_k else len(gold_set)
    return hits / max(denom, 1)


def _precision_at_k(ranked_ids: list[str], gold_set: set[str], k: int) -> float:
    top_k = list(dict.fromkeys(ranked_ids[:k]))
    if not top_k:
        return 0.0
    hits = sum(1 for iid in top_k if iid in gold_set)
    return hits / len(top_k)


def _policy_matches_spec(cited_id: str, required_specs: list[str]) -> bool:
    for req in required_specs:
        alts = req.split("|")
        if cited_id in alts:
            return True
    return False


def _evaluate_baseline_retrieval(dev_cases: list[dict[str, Any]], data_dir: Path) -> dict[str, Any]:
    """Independently measure retrieval quality of unchanged baseline/baseline.py."""
    base_mod = _load_baseline_module()
    cat_df = pd.read_csv(data_dir / "catalogue.csv", dtype={"product_id": str})
    b_index = base_mod.Index(cat_df)

    per_question: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in dev_cases:
        qtext = case["contextual_query"]
        low = qtext.lower()
        t0 = time.perf_counter()

        # Baseline out-of-catalogue check
        toks = set(base_mod.tokens(low))
        laptop_ok = re.search(r"laptop (bag|sleeve|backpack|wala)|backpack", low)
        unsupported_detected = bool(
            (toks & base_mod.OUT_OF_CATALOGUE)
            and not (laptop_ok and toks & base_mod.OUT_OF_CATALOGUE == {"laptop"})
        )

        # Baseline policy routing
        pol_ids: list[str] = []
        for rx, sec in base_mod.POLICY_RULES:
            if re.search(rx, low) and not re.search(r"[A-Z][a-z]+[A-Z]", qtext):
                pol_ids.append(sec)
                break

        # Baseline product retrieval
        prod_ids: list[str] = []
        if not unsupported_detected:
            scores = b_index.search(qtext)
            top = scores.iloc[0]
            if top >= 4.0:
                if base_mod.SUPER_CHEAP.search(low) or base_mod.SUPER_COSTLY.search(low):
                    near = scores[scores >= 0.8 * top]
                    pool = cat_df.loc[near.index]
                    r = (
                        pool.loc[pool.price_inr.idxmin()]
                        if base_mod.SUPER_CHEAP.search(low)
                        else pool.loc[pool.price_inr.idxmax()]
                    )
                    prod_ids = [r.product_id] + [
                        p for p in cat_df.loc[scores.index[:10], "product_id"] if p != r.product_id
                    ][:9]
                else:
                    prod_ids = list(cat_df.loc[scores.index[:10], "product_id"])

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        latencies.append(lat_ms)
        per_question.append(
            {
                "question_id": case["question_id"],
                "question_type": case["question_type"],
                "ranked_product_ids": prod_ids,
                "eligible_product_ids": prod_ids,
                "ranked_policy_ids": pol_ids,
                "unsupported_detected": unsupported_detected,
                "constraint_violations": 0,
                "latency_ms": lat_ms,
            }
        )

    return _aggregate_metrics("1_official_baseline_retrieval", dev_cases, per_question, latencies)


def _evaluate_engine_mode(
    system_name: str,
    service: RetrievalService,
    dev_cases: list[dict[str, Any]],
    *,
    product_mode: str,
    auto_constraints: bool,
    policy_mode: str,
) -> dict[str, Any]:
    per_question: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in dev_cases:
        qtext = case["contextual_query"]
        qtype = case["question_type"]

        t0 = time.perf_counter()
        prod_res = service.retrieve_products(
            RetrievalQuery(
                query=qtext,
                limit=10,
                mode=product_mode,  # type: ignore[arg-type]
                auto_extract_constraints=auto_constraints,
                detect_comparisons=auto_constraints,
            )
        )
        pol_res = service.retrieve_policies(
            PolicyRetrievalQuery(
                query=case["question_text"],
                limit=5,
                mode=policy_mode if policy_mode in ("hybrid", "exact_only", "lexical_fts5", "semantic_faiss") else "hybrid",  # type: ignore[arg-type]
            )
        )
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        latencies.append(prod_res.latency_ms if qtype != "answer_policy" else pol_res.latency_ms)

        ranked_pids = [c.product_id for c in prod_res.ranked_candidates]
        violations = sum(1 for c in prod_res.ranked_candidates if not c.constraint_validation.passed)
        unsupported_flag = prod_res.category_gate.status == "unsupported_type"

        per_question.append(
            {
                "question_id": case["question_id"],
                "question_type": qtype,
                "ranked_product_ids": ranked_pids,
                "eligible_product_ids": prod_res.eligible_product_ids,
                "ranked_policy_ids": [c.section_id for c in pol_res.candidates],
                "policy_gap_signals": pol_res.policy_gap_signals,
                "unsupported_detected": unsupported_flag,
                "constraint_violations": violations,
                "latency_ms": prod_res.latency_ms if qtype != "answer_policy" else pol_res.latency_ms,
                "total_both_ms": lat_ms,
            }
        )

    return _aggregate_metrics(system_name, dev_cases, per_question, latencies)


def _aggregate_metrics(
    system_name: str,
    dev_cases: list[dict[str, Any]],
    per_question: list[dict[str, Any]],
    latencies: list[float],
) -> dict[str, Any]:
    by_qid = {r["question_id"]: r for r in per_question}

    # 1. Answerable product queries (acceptable_product_ids non-empty and expected_action == 'answer': n=18)
    answer_prod_cases = [
        c for c in dev_cases if c["expected_action"] == "answer" and len(c["acceptable_product_ids"]) > 0
    ]
    # Also track all product-linked queries including refuse_unanswerable (n=21)
    all_entity_prod_cases = [c for c in dev_cases if len(c["acceptable_product_ids"]) > 0]

    def _prod_suite(cases: list[dict[str, Any]]) -> dict[str, Any]:
        if not cases:
            return {"count": 0}
        h1, h3, h5, h10, mrr, rec5, rec10, prec1, prec5 = [], [], [], [], [], [], [], [], []
        for c in cases:
            gold = set(c["acceptable_product_ids"])
            preds = by_qid[c["question_id"]]["ranked_product_ids"]
            h1.append(_hit_at_k(preds, gold, 1))
            h3.append(_hit_at_k(preds, gold, 3))
            h5.append(_hit_at_k(preds, gold, 5))
            h10.append(_hit_at_k(preds, gold, 10))
            mrr.append(_reciprocal_rank(preds, gold))
            rec5.append(_recall_at_k(preds, gold, 5, cap_denom_at_k=True))
            rec10.append(_recall_at_k(preds, gold, 10, cap_denom_at_k=True))
            prec1.append(_precision_at_k(preds, gold, 1))
            prec5.append(_precision_at_k(preds, gold, 5))
        return {
            "count": len(cases),
            "hit_at_1": round(float(np.mean(h1)), 4),
            "hit_at_3": round(float(np.mean(h3)), 4),
            "hit_at_5": round(float(np.mean(h5)), 4),
            "hit_at_10": round(float(np.mean(h10)), 4),
            "mrr": round(float(np.mean(mrr)), 4),
            "recall_at_5_capped": round(float(np.mean(rec5)), 4),
            "recall_at_10_capped": round(float(np.mean(rec10)), 4),
            "precision_at_1": round(float(np.mean(prec1)), 4),
            "precision_at_5": round(float(np.mean(prec5)), 4),
        }

    # Subtype breakdown
    subtypes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in all_entity_prod_cases:
        subtypes[c["question_type"]].append(c)
    by_subtype = {st: _prod_suite(cs) for st, cs in sorted(subtypes.items())}

    # 2. Clarification candidate coverage (clarify_ambiguous: n=8)
    clarify_cases = [c for c in dev_cases if c["expected_action"] == "clarify"]
    cl_rec5, cl_rec10, cl_elig_rec, cl_min2, cl_prec5 = [], [], [], [], []
    for c in clarify_cases:
        gold = set(c["clarify_candidate_ids"])
        rec = by_qid[c["question_id"]]
        preds = rec["ranked_product_ids"]
        elig = set(rec["eligible_product_ids"])
        cl_rec5.append(_recall_at_k(preds, gold, 5, cap_denom_at_k=True))
        cl_rec10.append(_recall_at_k(preds, gold, 10, cap_denom_at_k=False))
        cl_elig_rec.append(len(elig & gold) / max(len(gold), 1))
        cl_min2.append(1.0 if sum(1 for p in preds[:5] if p in gold) >= 2 else 0.0)
        cl_prec5.append(_precision_at_k(preds, gold, 5))

    # 3. Policy subsection retrieval (answer_policy: n=4)
    policy_cases = [c for c in dev_cases if c["question_type"] == "answer_policy"]
    pol_h1, pol_h3, pol_mrr = [], [], []
    for c in policy_cases:
        req_specs = c["policy_sections"]
        p_preds = by_qid[c["question_id"]]["ranked_policy_ids"]
        hit1 = 1.0 if (p_preds and _policy_matches_spec(p_preds[0], req_specs)) else 0.0
        hit3 = 1.0 if any(_policy_matches_spec(pid, req_specs) for pid in p_preds[:3]) else 0.0
        rr = 0.0
        for idx, pid in enumerate(p_preds, start=1):
            if _policy_matches_spec(pid, req_specs):
                rr = 1.0 / idx
                break
        pol_h1.append(hit1)
        pol_h3.append(hit3)
        pol_mrr.append(rr)

    # 4. Unsupported-category detection (refuse_out_of_catalogue: n=6 vs in-catalogue product queries: n=29)
    ooc_cases = [c for c in dev_cases if c["question_type"] == "refuse_out_of_catalogue"]
    in_cat_prod_cases = [
        c
        for c in dev_cases
        if c["question_type"] not in ("refuse_out_of_catalogue", "answer_policy", "refuse_policy_gap")
    ]
    tp_ooc = sum(1 for c in ooc_cases if by_qid[c["question_id"]]["unsupported_detected"])
    fp_ooc = sum(1 for c in in_cat_prod_cases if by_qid[c["question_id"]]["unsupported_detected"])
    zero_false_prod = sum(1 for c in ooc_cases if len(by_qid[c["question_id"]]["ranked_product_ids"]) == 0)

    ooc_recall = tp_ooc / max(len(ooc_cases), 1)
    ooc_prec = tp_ooc / max(tp_ooc + fp_ooc, 1) if (tp_ooc + fp_ooc) > 0 else 0.0

    # 5. Constraint violations & latency
    total_violations = sum(r["constraint_violations"] for r in per_question)
    lat_arr = np.array(latencies, dtype=float) if latencies else np.array([0.0])

    # Identify remaining retrieval misses in this mode for error inspection
    misses: list[dict[str, Any]] = []
    for c in answer_prod_cases:
        gold = set(c["acceptable_product_ids"])
        preds = by_qid[c["question_id"]]["ranked_product_ids"]
        if not preds or preds[0] not in gold:
            misses.append(
                {
                    "question_id": c["question_id"],
                    "question_type": c["question_type"],
                    "query": c["contextual_query"],
                    "top_3_predicted": preds[:3],
                    "acceptable_sample": sorted(gold)[:3],
                }
            )
    for c in clarify_cases:
        gold = set(c["clarify_candidate_ids"])
        preds = by_qid[c["question_id"]]["ranked_product_ids"]
        if sum(1 for p in preds[:5] if p in gold) < 2:
            misses.append(
                {
                    "question_id": c["question_id"],
                    "question_type": c["question_type"],
                    "query": c["contextual_query"],
                    "top_5_predicted": preds[:5],
                    "clarify_candidates": sorted(gold)[:5],
                }
            )
    for c in policy_cases:
        p_preds = by_qid[c["question_id"]]["ranked_policy_ids"]
        if not p_preds or not _policy_matches_spec(p_preds[0], c["policy_sections"]):
            misses.append(
                {
                    "question_id": c["question_id"],
                    "question_type": "answer_policy",
                    "query": c["question_text"],
                    "top_3_predicted": p_preds[:3],
                    "expected_policy": c["policy_sections"],
                }
            )

    return {
        "system": system_name,
        "answerable_products": _prod_suite(answer_prod_cases),
        "all_entity_linked_products": _prod_suite(all_entity_prod_cases),
        "by_question_subtype": by_subtype,
        "clarification_coverage": {
            "count": len(clarify_cases),
            "min2_hit_rate_at_5": round(float(np.mean(cl_min2)), 4),
            "recall_at_5_capped": round(float(np.mean(cl_rec5)), 4),
            "recall_at_10_full": round(float(np.mean(cl_rec10)), 4),
            "eligible_set_full_recall": round(float(np.mean(cl_elig_rec)), 4),
            "precision_at_5": round(float(np.mean(cl_prec5)), 4),
        },
        "policy_subsection_retrieval": {
            "count": len(policy_cases),
            "hit_at_1": round(float(np.mean(pol_h1)), 4),
            "hit_at_3": round(float(np.mean(pol_h3)), 4),
            "mrr": round(float(np.mean(pol_mrr)), 4),
        },
        "unsupported_category_detection": {
            "out_of_catalogue_count": len(ooc_cases),
            "in_catalogue_product_count": len(in_cat_prod_cases),
            "true_positives": tp_ooc,
            "false_positives": fp_ooc,
            "recall": round(ooc_recall, 4),
            "precision": round(ooc_prec, 4),
            "zero_false_product_match_rate": round(zero_false_prod / max(len(ooc_cases), 1), 4),
        },
        "mandatory_constraint_violations": total_violations,
        "latency_ms": {
            "mean": round(float(lat_arr.mean()), 2),
            "median_p50": round(float(np.percentile(lat_arr, 50)), 2),
            "p95": round(float(np.percentile(lat_arr, 95)), 2),
            "max": round(float(lat_arr.max()), 2),
        },
        "remaining_misses": misses,
    }


def _render_markdown_report(payload: dict[str, Any]) -> str:
    systems = payload["ablation_results"]
    prod_main = next(s for s in systems if s["system"] == "7_hybrid_constrained")

    lines = [
        "# RealityCheck 2.0 — Phase 2 Retrieval Evaluation & 7-Way Ablation Report",
        "",
        "> **Important Note:** All metrics below are **Phase 2 retrieval diagnostics** measured against `questions_dev_truth.jsonl` (40 development questions). They are **not** the official end-to-end `evaluate.py` primary score.",
        "",
        "## 1. Cold & Warm Performance Profile",
        "",
        f"- **Cold Service Initialization + First Hybrid Query:** `{payload['cold_vs_warm_ms']['cold_first_query_total_ms']} ms`",
        f"- **Warm Hybrid Constrained Query (Mean / P50 / P95):** `{prod_main['latency_ms']['mean']} ms` / `{prod_main['latency_ms']['median_p50']} ms` / `{prod_main['latency_ms']['p95']} ms`",
        f"- **Mandatory Constraint Violations (`7_hybrid_constrained`):** **`{prod_main['mandatory_constraint_violations']}`**",
        "",
        "## 2. 7-Way Retrieval Ablation Study (Plus Character 3-Gram Channel)",
        "",
        "| System / Ablation Mode | Answer Hit@1 (n=18) | Answer Hit@5 (n=18) | Answer MRR | Answer Prec@5 | Clarify >=2@5 (n=8) | Clarify Prec@5 | Policy Hit@1 (n=4) | OOC Zero-False-Match (n=6) | Violations | Mean / P95 Latency (ms) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]

    for s in systems:
        ap = s["answerable_products"]
        cl = s["clarification_coverage"]
        po = s["policy_subsection_retrieval"]
        oo = s["unsupported_category_detection"]
        lt = s["latency_ms"]
        lines.append(
            f"| `{s['system']}` | **{ap['hit_at_1']:.4f}** | **{ap['hit_at_5']:.4f}** | **{ap['mrr']:.4f}** | {ap['precision_at_5']:.4f} | "
            f"**{cl['min2_hit_rate_at_5']:.4f}** | {cl['precision_at_5']:.4f} | **{po['hit_at_1']:.4f}** | **{oo['zero_false_product_match_rate']:.4f}** | "
            f"{s['mandatory_constraint_violations']} | {lt['mean']:.2f} / {lt['p95']:.2f} |"
        )

    lines.extend(
        [
            "",
            "## 3. Detailed Metrics for `7_hybrid_constrained` by Question Subtype",
            "",
            "| Question Subtype | Count | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR | Recall@5 | Precision@1 | Precision@5 |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for st, vals in prod_main["by_question_subtype"].items():
        lines.append(
            f"| `{st}` | {vals['count']} | {vals['hit_at_1']:.4f} | {vals['hit_at_3']:.4f} | {vals['hit_at_5']:.4f} | "
            f"{vals['hit_at_10']:.4f} | {vals['mrr']:.4f} | {vals['recall_at_5_capped']:.4f} | {vals['precision_at_1']:.4f} | {vals['precision_at_5']:.4f} |"
        )

    cl_main = prod_main["clarification_coverage"]
    po_main = prod_main["policy_subsection_retrieval"]
    oo_main = prod_main["unsupported_category_detection"]
    lines.extend(
        [
            "",
            "## 4. Clarification, Policy & Out-of-Catalogue Gate Summary (`7_hybrid_constrained`)",
            "",
            f"- **Clarification Candidate Coverage (`n={cl_main['count']}`):** Min-2 Candidate Hit@5 = **`{cl_main['min2_hit_rate_at_5']:.4f}`**, Capped Recall@5 = **`{cl_main['recall_at_5_capped']:.4f}`**, Full Eligible-Set Recall = **`{cl_main['eligible_set_full_recall']:.4f}`**, Precision@5 = **`{cl_main['precision_at_5']:.4f}`**",
            f"- **Policy Subsection Retrieval (`n={po_main['count']}`):** Hit@1 = **`{po_main['hit_at_1']:.4f}`**, Hit@3 = **`{po_main['hit_at_3']:.4f}`**, MRR = **`{po_main['mrr']:.4f}`**",
            f"- **Unsupported-Category Gate (`n={oo_main['out_of_catalogue_count']}` OOC, `n={oo_main['in_catalogue_product_count']}` in-catalogue):** Recall = **`{oo_main['recall']:.4f}`**, Precision = **`{oo_main['precision']:.4f}`** (`{oo_main['false_positives']}` false positives), Zero-False-Product-Match Rate = **`{oo_main['zero_false_product_match_rate']:.4f}`**",
            "",
            "## 5. Remaining Retrieval Misses in `7_hybrid_constrained`",
            "",
        ]
    )
    if not prod_main["remaining_misses"]:
        lines.append("- **0 retrieval misses** observed on the 40-question development set across product, clarification, and policy retrieval.")
    else:
        for m in prod_main["remaining_misses"]:
            lines.append(f"- `{m['question_id']}` (`{m['question_type']}`): `{m}`")

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Phase 2 retrieval and run 7-way ablation study.")
    parser.add_argument("--data-dir", default=str(FULL_CODE_ROOT / "data"))
    parser.add_argument("--db-path", default=str(FULL_CODE_ROOT / "storage" / "realitycheck.db"))
    parser.add_argument("--indexes-dir", default=str(FULL_CODE_ROOT / "storage" / "indexes"))
    parser.add_argument("--models-dir", default=str(FULL_CODE_ROOT / "models"))
    parser.add_argument("--out-dir", default=str(FULL_CODE_ROOT / "evaluation" / "reports"))
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir).resolve()
    db_path = Path(args.db_path).resolve()
    indexes_dir = Path(args.indexes_dir).resolve()
    models_dir = Path(args.models_dir).resolve()
    out_dir = Path(args.out_dir).resolve()

    dev_cases = _load_dev_truth(data_dir / "questions_dev_truth.jsonl")

    # Measure cold initialization + first hybrid query
    t_cold = time.perf_counter()
    service = RetrievalService(
        db_path=db_path,
        indexes_dir=indexes_dir,
        models_dir=models_dir,
        embedding_model_name="all-MiniLM-L6-v2",
    )
    _ = service.retrieve_products(RetrievalQuery(query="Chargit QuillBolt red earphones", limit=5))
    cold_ms = round((time.perf_counter() - t_cold) * 1000.0, 2)

    t_warm = time.perf_counter()
    _ = service.retrieve_products(RetrievalQuery(query="Chargit QuillBolt red earphones", limit=5))
    warm_single_ms = round((time.perf_counter() - t_warm) * 1000.0, 2)

    ablation_results = [
        _evaluate_baseline_retrieval(dev_cases, data_dir),
        _evaluate_engine_mode(
            "2_exact_matching_only",
            service,
            dev_cases,
            product_mode="exact_only",
            auto_constraints=False,
            policy_mode="exact_only",
        ),
        _evaluate_engine_mode(
            "3_fts5_lexical_only",
            service,
            dev_cases,
            product_mode="lexical_fts5",
            auto_constraints=False,
            policy_mode="lexical_fts5",
        ),
        _evaluate_engine_mode(
            "4a_rapidfuzz_only",
            service,
            dev_cases,
            product_mode="fuzzy_rapidfuzz",
            auto_constraints=False,
            policy_mode="lexical_fts5",
        ),
        _evaluate_engine_mode(
            "4b_char_3gram_only",
            service,
            dev_cases,
            product_mode="char_ngram",
            auto_constraints=False,
            policy_mode="lexical_fts5",
        ),
        _evaluate_engine_mode(
            "5_faiss_semantic_only",
            service,
            dev_cases,
            product_mode="semantic_faiss",
            auto_constraints=False,
            policy_mode="semantic_faiss",
        ),
        _evaluate_engine_mode(
            "6_hybrid_unconstrained",
            service,
            dev_cases,
            product_mode="hybrid",
            auto_constraints=False,
            policy_mode="hybrid",
        ),
        _evaluate_engine_mode(
            "7_hybrid_constrained",
            service,
            dev_cases,
            product_mode="hybrid_constrained",
            auto_constraints=True,
            policy_mode="hybrid",
        ),
    ]

    status = service.status()
    payload = {
        "note": "Phase 2 retrieval diagnostics on questions_dev_truth.jsonl (NOT official evaluate.py primary score).",
        "n_dev_questions": len(dev_cases),
        "cold_vs_warm_ms": {
            "cold_first_query_total_ms": cold_ms,
            "warm_repeat_query_ms": warm_single_ms,
        },
        "retrieval_status": status.model_dump(mode="json"),
        "ablation_results": ablation_results,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "retrieval_evaluation.json"
    md_path = out_dir / "retrieval_evaluation.md"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(_render_markdown_report(payload), encoding="utf-8")

    print(_render_markdown_report(payload))
    print(f"Saved reports:\n  - {json_path}\n  - {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
