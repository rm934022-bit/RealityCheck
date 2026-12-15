"""Optional blind evaluation interface for independent multi-turn or single-turn question batches.

Allows another team member to submit unseen JSONL/CSV questions locally without committing
test questions or expected answers inside the agent source tree.

Input JSONL format (per line):
  {"case_id": "BLIND-001", "turns": [{"query": "..."}, {"query": "..."}]}
or:
  {"question_id": "Q1", "query": "..."}

Usage:
  FULL_CODE/.venv/bin/python FULL_CODE/scripts/run_blind_eval.py \
      --input /path/to/blind_questions.jsonl \
      --output /path/to/blind_results.jsonl
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from pathlib import Path

FULL_CODE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.services.shopping_assistant import ShoppingAssistantService  # noqa: E402


def _load_cases(input_path: Path) -> list[dict[str, object]]:
    cases: list[dict[str, object]] = []
    if input_path.suffix.lower() == ".csv":
        with input_path.open("r", encoding="utf-8") as f:
            for idx, row in enumerate(csv.DictReader(f), start=1):
                q = (row.get("query") or row.get("question") or "").strip()
                if not q:
                    continue
                cases.append(
                    {
                        "case_id": row.get("question_id") or row.get("case_id") or f"BLIND-{idx:03d}",
                        "turns": [{"query": q}],
                    }
                )
        return cases

    with input_path.open("r", encoding="utf-8") as f:
        for idx, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if "turns" in obj:
                cases.append(
                    {
                        "case_id": obj.get("case_id") or f"BLIND-{idx:03d}",
                        "turns": obj["turns"],
                    }
                )
            else:
                q = str(obj.get("query") or obj.get("question") or "").strip()
                cases.append(
                    {
                        "case_id": obj.get("question_id") or obj.get("case_id") or f"BLIND-{idx:03d}",
                        "turns": [{"query": q}],
                    }
                )
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description="Run RealityCheck on an external blind question set.")
    parser.add_argument("--input", required=True, type=Path, help="Path to blind JSONL or CSV questions file")
    parser.add_argument("--output", required=True, type=Path, help="Path to write JSONL predictions + verification metadata")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 1

    settings = get_settings()
    cases = _load_cases(args.input)

    with tempfile.TemporaryDirectory() as tmpdir:
        svc = ShoppingAssistantService(
            db_path=settings.db_path,
            conversations_db_path=Path(tmpdir) / "blind_convs.db",
            indexes_dir=settings.indexes_dir,
            models_dir=settings.models_dir,
            embedding_model_name=settings.embedding_model_name,
            enable_optional_llm=settings.enable_optional_llm,
        )
        svc.warmup()

        args.output.parent.mkdir(parents=True, exist_ok=True)
        ver_counts: dict[str, int] = {}
        with args.output.open("w", encoding="utf-8") as out_f:
            for case in cases:
                cid = str(case["case_id"])
                st = svc.create_conversation(conversation_id=cid)
                for t_idx, turn_obj in enumerate(case["turns"], start=1):  # type: ignore[arg-type]
                    q = str(turn_obj["query"])
                    res = svc.handle_turn(
                        conversation_id=st.conversation_id,
                        session_token=st.session_token,
                        turn=t_idx,
                        question_id=f"{cid}-T{t_idx}",
                        user_query=q,
                    )
                    v = res.diagnostics.verification
                    ver_counts[v.release_status.value] = ver_counts.get(v.release_status.value, 0) + 1
                    row = {
                        "case_id": cid,
                        "turn": t_idx,
                        "query": q,
                        "response": res.response.model_dump(mode="json"),
                        "verification": {
                            "release_status": v.release_status.value,
                            "verification_scope": v.verification_scope,
                            "facts_verified": v.facts_verified,
                            "relevance_verified": v.relevance_verified,
                            "policy_verified": v.policy_verified,
                            "comparison_verified": v.comparison_verified,
                            "adjustments": v.adjustments,
                        },
                        "reason_code": res.diagnostics.reason_code.value,
                    }
                    out_f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"Blind evaluation complete: {len(cases)} cases -> {args.output}")
    print(f"Verification distribution: {json.dumps(ver_counts, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
