#!/usr/bin/env python3
"""Diagnostic failure analyzer for baseline predictions on the development set.

NOTE: Development-only evaluation diagnostic script. Production backend code never imports
this script or reads questions_dev_truth.jsonl.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]

FAILURE_CATEGORIES: tuple[str, ...] = (
    "incorrect_action",
    "incorrect_product_retrieval",
    "misspelled_product_identification",
    "incorrect_ambiguity_handling",
    "missing_required_facts",
    "incorrect_policy_retrieval",
    "missing_conversation_context",
    "incorrect_filtering",
    "incorrect_refusal",
    "citation_problems",
    "price_hallucinations",
)


def _load_jsonl_dict(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            records[obj["question_id"]] = obj
    return records


def classify_question_failures(
    truth: dict[str, Any],
    pred: dict[str, Any],
    detail: dict[str, Any],
) -> tuple[list[str], str]:
    """Classify a non-perfect dev prediction into generalizable failure categories."""
    cats: list[str] = []
    reasons: list[str] = []

    qtext = truth["question_text"]
    qtype = truth["question_type"]
    exp_action = truth["expected_action"]
    pred_action = pred["action"]
    cited_pids = set(pred.get("cited_product_ids", []))
    acceptable_pids = set(truth.get("acceptable_product_ids", []))
    clarify_cands = set(truth.get("clarify_candidate_ids", []))
    issues = detail.get("issues", [])

    # 1. Price hallucinations
    if detail.get("hallucinated_prices", 0) > 0:
        cats.append("price_hallucinations")
        reasons.append(f"{detail['hallucinated_prices']} hallucinated price(s)")

    # 2. Incorrect action & refusal/ambiguity mistakes
    if detail.get("action_correct", 0) < 1.0:
        cats.append("incorrect_action")
        reasons.append(f"predicted {pred_action!r} instead of {exp_action!r}")

        if exp_action == "refuse" or pred_action == "refuse":
            cats.append("incorrect_refusal")
            if exp_action == "refuse":
                reasons.append(f"missed refusal on {qtype}")
            else:
                reasons.append(f"false refusal on {qtype}")

        if exp_action == "clarify" or pred_action == "clarify":
            cats.append("incorrect_ambiguity_handling")

    # 3. Misspelled brand or split CamelCase product-line identification
    qlow = qtext.lower()
    has_split_or_typo_line = any(
        phrase in qlow
        for phrase in ("krida ", "ion flex", "breeze prime", "ripple flex", "terra fusion", "vega dash")
    )
    if has_split_or_typo_line and detail["score"] < 1.0:
        if (acceptable_pids and not (cited_pids & acceptable_pids)) or (
            clarify_cands and cited_pids != clarify_cands
        ) or pred_action != exp_action:
            cats.append("misspelled_product_identification")
            reasons.append("failed to match misspelled brand or space-split CamelCase product line")

    # 4. Product retrieval & filtering errors
    if acceptable_pids and exp_action == "answer":
        if not (cited_pids & acceptable_pids):
            cats.append("incorrect_product_retrieval")
            reasons.append("zero acceptable product IDs retrieved")
        if qtype in ("answer_filter", "answer_superlative") and not (cited_pids <= acceptable_pids):
            cats.append("incorrect_filtering")
            reasons.append("ignored structured unit, budget, or stock availability filter")

    if exp_action == "refuse" and qtype == "refuse_out_of_catalogue" and cited_pids:
        cats.append("incorrect_product_retrieval")
        reasons.append("spurious keyword overlap on numeric/colour modifier without category/head-noun match")

    # 5. Ambiguity handling precision on clarify questions
    if exp_action == "clarify" and pred_action == "clarify" and detail.get("helpful", 0.0) < 1.0:
        if "incorrect_ambiguity_handling" not in cats:
            cats.append("incorrect_ambiguity_handling")
        reasons.append(
            f"clarification candidate mismatch/dilution (helpful={detail.get('helpful', 0.0):.2f})"
        )

    # 6. Policy retrieval errors
    if qtype == "answer_policy" and detail["score"] < 1.0:
        cats.append("incorrect_policy_retrieval")
        reasons.append(
            f"cited {pred.get('cited_policy_sections', [])} instead of required {truth.get('policy_sections', [])}"
        )

    # 7. Missing required structured facts
    if any("required fact not stated" in iss for iss in issues):
        cats.append("missing_required_facts")
        missing_facts = [iss.split(": ", 1)[1] for iss in issues if "required fact not stated" in iss]
        reasons.append(f"omitted stated_facts for {', '.join(missing_facts)}")

    # 8. Conversation context limitations on multi-turn follow-ups
    if int(truth.get("turn", 1)) > 1 and detail["score"] < 1.0:
        cats.append("missing_conversation_context")
        reasons.append("multi-turn follow-up did not carry forward structured intent/required stock facts")

    # 9. Citation precision / relevance problems
    if any("no relevant citation" in iss or "none of the right products was cited" in iss for iss in issues) or (
        detail.get("action_correct", 0) == 1.0
        and exp_action in ("answer", "clarify")
        and detail.get("helpful", 1.0) < 1.0
        and (
            (clarify_cands and not (cited_pids <= clarify_cands))
            or (qtype == "answer_compare" and len(cited_pids & acceptable_pids) < len(acceptable_pids))
        )
    ):
        cats.append("citation_problems")

    return list(dict.fromkeys(cats)), "; ".join(dict.fromkeys(reasons))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze baseline development failures.")
    parser.add_argument(
        "--score-json",
        default=str(FULL_CODE_ROOT / "evaluation" / "reports" / "baseline_dev_score.json"),
    )
    parser.add_argument(
        "--details-jsonl",
        default=str(FULL_CODE_ROOT / "evaluation" / "reports" / "score_details.jsonl"),
    )
    parser.add_argument(
        "--predictions-jsonl",
        default=str(FULL_CODE_ROOT / "evaluation" / "reports" / "baseline_dev_predictions.jsonl"),
    )
    parser.add_argument(
        "--truth-jsonl",
        default=str(FULL_CODE_ROOT / "data" / "questions_dev_truth.jsonl"),
    )
    parser.add_argument(
        "--out-dir",
        default=str(FULL_CODE_ROOT / "evaluation" / "reports"),
    )
    args = parser.parse_args(argv)

    score_report = json.loads(Path(args.score_json).read_text(encoding="utf-8"))
    details_map = _load_jsonl_dict(Path(args.details_jsonl))
    preds_map = _load_jsonl_dict(Path(args.predictions_jsonl))
    truth_map = _load_jsonl_dict(Path(args.truth_jsonl))

    grouped: dict[str, list[dict[str, Any]]] = {cat: [] for cat in FAILURE_CATEGORIES}
    imperfect_cases: list[dict[str, Any]] = []
    perfect_count = 0

    for qid, truth in truth_map.items():
        detail = details_map[qid]
        pred = preds_map[qid]
        if detail["score"] >= 0.999999:
            perfect_count += 1
            continue

        categories, diagnosis = classify_question_failures(truth, pred, detail)
        entry = {
            "question_id": qid,
            "conversation_id": truth["conversation_id"],
            "turn": truth["turn"],
            "question_type": truth["question_type"],
            "question_text": truth["question_text"],
            "expected_action": truth["expected_action"],
            "predicted_action": pred["action"],
            "score": round(float(detail["score"]), 4),
            "points_lost": round(1.0 - float(detail["score"]), 4),
            "issues": detail.get("issues", []),
            "failure_categories": categories,
            "diagnosis": diagnosis,
        }
        imperfect_cases.append(entry)
        for cat in categories:
            grouped[cat].append(entry)

    total_points_lost = round(sum(c["points_lost"] for c in imperfect_cases), 4)
    summary_payload = {
        "primary_score": score_report["primary_score"],
        "total_questions": len(truth_map),
        "perfect_questions": perfect_count,
        "imperfect_questions": len(imperfect_cases),
        "total_points_lost": total_points_lost,
        "components": score_report["components"],
        "latency_ms": score_report["latency_ms"],
        "tokens": score_report["tokens"],
        "failure_category_counts": {k: len(v) for k, v in grouped.items()},
        "architectural_notes": {
            "missing_conversation_context": (
                "In addition to Q-KF5FBDIZ losing 0.10 on turn-2 stock_status facts, baseline.py line 103 "
                "only prepends prior turns when len(text.split()) <= 5 and performs zero structured budget/attribute "
                "inheritance (on turn-2 Q-NMB578C9, '600 ke andar' is not parsed as price_inr <= 600 at all)."
            ),
            "price_hallucinations": (
                "0 hallucinated prices occurred because baseline.py copies int(price_inr) directly from catalogue.csv. "
                "This deterministic price-copying invariant must be preserved when adding LLM wording in later phases."
            ),
        },
        "imperfect_questions_detail": sorted(imperfect_cases, key=lambda x: (x["score"], x["question_id"])),
        "grouped_by_category": {
            k: [item["question_id"] for item in v] for k, v in grouped.items()
        },
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_out = out_dir / "baseline_failure_analysis.json"
    md_out = out_dir / "baseline_failure_analysis.md"

    json_out.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md_lines = [
        "# RealityCheck 2.0 — Official Baseline Failure Analysis (Development Set)",
        "",
        "## 1. Headline Metrics (`evaluate.py` on `questions_dev.csv`)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| **Primary Score** | **{score_report['primary_score']:.4f}** (max 1.0000) |",
        f"| Perfect Questions (`score == 1.0`) | **{perfect_count} / {len(truth_map)}** |",
        f"| Imperfect / Failed Questions (`score < 1.0`) | **{len(imperfect_cases)} / {len(truth_map)}** ({total_points_lost:.2f} total points lost) |",
        f"| Action Accuracy | **{score_report['components']['action_accuracy']:.4f}** |",
        f"| Grounded Rate (when action correct) | **{score_report['components']['grounded_rate_when_action_correct']:.4f}** |",
        f"| Grounded Rate (all answered) | **{score_report['components']['grounded_rate_all_answered']:.4f}** |",
        f"| Mean Helpfulness (when action correct) | **{score_report['components']['mean_helpfulness_when_action_correct']:.4f}** |",
        f"| Refusal P / R / F1 | **{score_report['components']['refusal']['precision']:.4f} / {score_report['components']['refusal']['recall']:.4f} / {score_report['components']['refusal']['f1']:.4f}** |",
        f"| Clarify P / R / F1 | **{score_report['components']['clarify']['precision']:.4f} / {score_report['components']['clarify']['recall']:.4f} / {score_report['components']['clarify']['f1']:.4f}** |",
        f"| Hallucinated Prices | **{score_report['components']['hallucinated_prices_total']}** (penalty `0.0`) |",
        f"| Latency (mean / p50 / p95 / max ms) | **{score_report['latency_ms']['mean']} / {score_report['latency_ms']['p50']} / {score_report['latency_ms']['p95']} / {score_report['latency_ms']['max']} ms** |",
        f"| Tokens (mean in / mean out) | **{score_report['tokens']['mean_in']} / {score_report['tokens']['mean_out']}** |",
        "",
        "## 2. Failure Breakdown Across Required Categories",
        "",
        "| Failure Category | Affected Dev Questions | Question IDs | Generalizable Root Cause |",
        "|---|---|---|---|",
    ]

    root_causes = {
        "incorrect_action": "7 questions chose the wrong final action (4 missed refusals, 1 false policy refusal, 2 false clarifications on split product lines), losing 100% of question credit.",
        "incorrect_product_retrieval": "Exact whitespace word-overlap misses unit variations (`65W` vs `65 W`), typos/CamelCase splits, and matches incidental colour/number tokens (`silver`, `12`, `13`) when head nouns are out-of-catalogue.",
        "misspelled_product_identification": "No CamelCase compound splitting (`RippleFlex` != `ripple flex`, `TerraFusion` != `terra fusion`, `BreezePrime` != `breeze prime`, `IonFlex` != `ion flex`) and no fuzzy brand matching (`krida` != `Kridaa`).",
        "incorrect_ambiguity_handling": "Ties raw TF-IDF scores without isolating brand + product line vs head noun, causing false `clarify` on unique products and noisy candidates on true ambiguities.",
        "missing_required_facts": "`ATTR_RULES` covers only 7 English keywords, missing Hinglish attribute queries (`kitni moti hai` -> `thickness_mm`), `shoe_compartment`, `connectivity`, second product prices in comparisons, and `stock_status` on out-of-stock lookups.",
        "incorrect_policy_retrieval": "12-regex first-match `POLICY_RULES` misses `free delivery` (2.1), maps hygiene-sealed `earbuds return` to `1.1` instead of `6.2`, and maps `warranty claim` to `3.1` instead of `3.4`/`1.7`.",
        "missing_conversation_context": "Prepends raw history strings only when `len(text.split()) <= 5`, carries no structured budget/material/entity state across turns, and fails to emit required stock facts on turn-2 resolved lookups.",
        "incorrect_filtering": "No structured SQL filtering for budgets (`600 ke andar`), stock availability (`jo stock me ho`), or numeric unit attributes (`65W`).",
        "incorrect_refusal": "`OUT_OF_CATALOGUE` is a tiny 18-word static set (`maggi noodles`, `redmi note 13`, `silver payal` slip through), while Hinglish attribute checks (`paani me chalega`) fail to trigger unanswerable refusals.",
        "citation_problems": "Irrelevant product/policy citations eliminate groundedness credit; single-item superlative logic omits the second SKU in pairwise comparisons (`purple ya teal`).",
        "price_hallucinations": "0 occurrences on dev because prices are copied deterministically from `catalogue.csv`; confirms that price strings and `stated_prices` must always be populated in code rather than generated freely by an LLM.",
    }

    for cat in FAILURE_CATEGORIES:
        qids = ", ".join(f"`{x['question_id']}`" for x in grouped[cat]) or "None observed on dev"
        md_lines.append(f"| `{cat}` | **{len(grouped[cat])}** | {qids} | {root_causes[cat]} |")

    md_lines.extend(
        [
            "",
            "## 3. Per-Question Diagnostic Table (All Imperfect Dev Predictions)",
            "",
            "| Question ID | Type | Expected -> Predicted | Score | Categories | Technical Diagnosis |",
            "|---|---|---|---|---|---|",
        ]
    )
    for item in sorted(imperfect_cases, key=lambda x: (x["score"], x["question_id"])):
        cat_str = ", ".join(f"`{c}`" for c in item["failure_categories"])
        md_lines.append(
            f"| `{item['question_id']}` | `{item['question_type']}` | `{item['expected_action']}` -> `{item['predicted_action']}` | **{item['score']:.2f}** | {cat_str} | {item['diagnosis']} |"
        )

    md_lines.extend(
        [
            "",
            "## 4. Generalizable Engineering Priorities for Phase 2",
            "",
            "1. **Brand & Product-Line Normalization + Fuzzy Matching:** Decompose CamelCase product lines (`RippleFlex` -> `ripple flex`) at index time and apply `rapidfuzz` character-level matching against the closed lexicon of 51 brands and product lines.",
            "2. **Head-Noun / Category Gate for Out-of-Catalogue Refusals:** Require a recognized product type / sub-category match before answering or clarifying so incidental tokens (`12 pack`, `13`, `silver`) never match unrelated categories.",
            "3. **Structured Constraint & Superlative Filtering via `ProductRepository`:** Parse budgets (`ke andar`, `under`, `below`), stock filters (`stock me ho`), exact colours/materials, and numeric units (`65W` -> `wattage_w = 65` / `output_w = 65`) into parameterized SQL filters.",
            "4. **Comprehensive Schema-Driven Attribute & Hinglish Lexicon:** Map all 158 catalogue attribute keys (including bilingual Hinglish phrases like `paani me chalega` -> `water_resistant`, `kitni moti` -> `thickness_mm`, `ghar pe dho sakte` -> `care`), distinguish missing vs `false` (and Policy `3.1` for missing `warranty_months`), and always include `stock_status` when an item is `out_of_stock` or `low_stock`.",
            "5. **Subsection-Level Policy Retrieval & Policy-Gap Detection:** Retrieve across all 30 policy subsections using section text + domain concepts (hygiene seals `6.1`–`6.3`, warranty claims `3.4`/`1.7`, delivery thresholds `2.1`, post-dispatch cancellation `5.2`) with explicit confidence thresholding to refuse uncovered topics (e.g. loyalty points, EMI, gift wrap).",
            "6. **Structured Multi-Turn Conversation State:** Track active entity candidates, sub-category, attribute constraints, and budget bounds across all turns of a `conversation_id` regardless of turn word count.",
            "",
        ]
    )
    md_out.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"Wrote baseline failure analysis to:\n  - {json_out}\n  - {md_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
