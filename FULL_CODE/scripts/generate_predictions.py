#!/usr/bin/env python3
"""Batch prediction generator calling the shared ShoppingAssistantService (Section 30).

Processes conversations in chronological turn order using a fresh isolated SQLite
conversation store per run. Never reads ground-truth files.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

FULL_CODE_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.schemas.submission import SubmissionBatch, SubmissionRecord  # noqa: E402
from app.services.question_loader import QuestionLoader  # noqa: E402
from app.services.shopping_assistant import ShoppingAssistantService  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate official R3 predictions JSONL using shared ShoppingAssistantService."
    )
    parser.add_argument(
        "--questions",
        type=Path,
        required=True,
        help="Path to official question CSV (e.g. data/questions_dev.csv).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Path to output official submission JSONL.",
    )
    parser.add_argument(
        "--retrieval-mode",
        type=str,
        default="hybrid_constrained",
        choices=[
            "hybrid_constrained",
            "hybrid",
            "exact_only",
            "lexical_fts5",
            "fuzzy_rapidfuzz",
            "char_ngram",
            "semantic_faiss",
        ],
        help="Retrieval mode (default: hybrid_constrained).",
    )
    parser.add_argument(
        "--conversations-db",
        type=Path,
        default=None,
        help="Optional SQLite conversation DB path (defaults to a fresh isolated temporary DB).",
    )
    parser.add_argument(
        "--no-fresh-state",
        action="store_true",
        help="Do not clear --conversations-db before running (by default every batch run uses fresh state).",
    )
    parser.add_argument(
        "--diagnostics-out",
        type=Path,
        default=None,
        help="Optional path to write separate internal turn diagnostics JSONL.",
    )
    args = parser.parse_args(argv)

    cfg = get_settings()
    loader = QuestionLoader()
    # QuestionLoader strictly blocks reading any truth or .jsonl file and orders turns 1..N per conversation
    ordered_questions = loader.load_csv(args.questions.resolve())

    temp_dir_ctx = None
    if args.conversations_db is None:
        temp_dir_ctx = tempfile.TemporaryDirectory(prefix="realitycheck_batch_conv_")
        conv_db_path = Path(temp_dir_ctx.name) / "batch_conversations.db"
    else:
        conv_db_path = args.conversations_db.resolve()

    try:
        assistant = ShoppingAssistantService(
            db_path=cfg.db_path,
            conversations_db_path=conv_db_path,
            indexes_dir=cfg.indexes_dir,
            models_dir=cfg.models_dir,
            embedding_model_name=cfg.embedding_model_name,
        )
        if not args.no_fresh_state:
            assistant.state_manager.repository.clear_all()

        # Warm up indexes/embedding provider once before per-question latency measurement
        _ = assistant._intel_svc  # triggers lazy init via _ensure_initialized below
        assistant._ensure_initialized()

        records_by_qid: dict[str, SubmissionRecord] = {}
        diag_lines: list[str] = []

        t_batch0 = time.perf_counter()
        for qrec in ordered_questions:
            turn_res = assistant.handle_turn(
                user_query=qrec.question_text,
                conversation_id=qrec.conversation_id,
                turn=qrec.turn,
                question_id=qrec.question_id,
                session_token=None,
                enforce_session_token_on_create=False,
                retrieval_mode=args.retrieval_mode,  # type: ignore[arg-type]
            )
            records_by_qid[qrec.question_id] = turn_res.response
            if args.diagnostics_out is not None:
                diag_payload = {
                    "question_id": qrec.question_id,
                    "conversation_id": qrec.conversation_id,
                    "turn": qrec.turn,
                    "question_text": qrec.question_text,
                    "predicted_action": turn_res.response.action.value,
                    "reason_code": turn_res.diagnostics.reason_code.value,
                    "topic_transition": turn_res.diagnostics.topic_transition.value,
                    "cited_product_ids": turn_res.response.cited_product_ids,
                    "cited_policy_sections": turn_res.response.cited_policy_sections,
                    "rule_trace": turn_res.diagnostics.rule_trace,
                    "safety_gate": turn_res.diagnostics.safety_gate.model_dump(mode="json"),
                    "latency_ms": turn_res.response.latency_ms,
                }
                diag_lines.append(json.dumps(diag_payload, ensure_ascii=False))

        batch = SubmissionBatch(records=[records_by_qid[q.question_id] for q in ordered_questions])
        out_path = args.out.resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(batch.to_jsonl(), encoding="utf-8")

        if args.diagnostics_out is not None:
            d_path = args.diagnostics_out.resolve()
            d_path.parent.mkdir(parents=True, exist_ok=True)
            d_path.write_text("\n".join(diag_lines) + "\n", encoding="utf-8")

        elapsed_s = time.perf_counter() - t_batch0
        print(
            f"Generated {len(batch.records)} verified official predictions in {elapsed_s:.2f}s -> {out_path}"
        )
        return 0
    finally:
        if temp_dir_ctx is not None:
            temp_dir_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
