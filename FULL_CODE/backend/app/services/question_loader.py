"""Official shopper question CSV loader enforcing turn ordering and truth isolation."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from pydantic import ValidationError

from app.core.exceptions import DatasetValidationError
from app.schemas.questions import ConversationThread, QuestionRecord

REQUIRED_QUESTION_COLUMNS: tuple[str, ...] = (
    "question_id",
    "conversation_id",
    "turn",
    "question_text",
)


class QuestionLoader:
    """Loader and validator for questions_dev.csv and questions_test.csv.

    Strictly isolated from questions_dev_truth.jsonl so production code never reads ground truth.
    """

    def load_csv(self, csv_path: Path) -> list[QuestionRecord]:
        """Load, validate, and chronologically order questions per conversation."""
        if "truth" in csv_path.name.lower() or csv_path.suffix.lower() == ".jsonl":
            raise DatasetValidationError(
                "Production QuestionLoader prohibits reading ground-truth or JSONL truth files.",
                details={"path": str(csv_path)},
            )
        if not csv_path.is_file():
            raise DatasetValidationError(
                f"Question CSV file not found: {csv_path}",
                details={"path": str(csv_path)},
            )
        try:
            text = csv_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise DatasetValidationError(
                f"Question CSV is not valid UTF-8: {csv_path}",
                details={"error": str(exc)},
            ) from exc

        reader = csv.DictReader(text.splitlines())
        if reader.fieldnames is None:
            raise DatasetValidationError(f"Question CSV {csv_path.name} has no header row.")
        missing_cols = [c for c in REQUIRED_QUESTION_COLUMNS if c not in reader.fieldnames]
        extra_cols = [c for c in reader.fieldnames if c not in REQUIRED_QUESTION_COLUMNS]
        if missing_cols or extra_cols:
            raise DatasetValidationError(
                f"Question CSV {csv_path.name} header does not match official schema.",
                details={"missing_columns": missing_cols, "unexpected_columns": extra_cols},
            )

        raw_records: list[QuestionRecord] = []
        seen_qids: dict[str, int] = {}
        for row_num, row in enumerate(reader, start=2):
            if None in row or any(v is None for v in row.values()):
                raise DatasetValidationError(
                    f"Malformed question CSV row at line {row_num} in {csv_path.name}.",
                    details={"line": row_num},
                )
            try:
                qrec = QuestionRecord.model_validate(row)
            except ValidationError as exc:
                raise DatasetValidationError(
                    f"Question validation failed at line {row_num} in {csv_path.name}.",
                    details={"line": row_num, "errors": exc.errors()},
                ) from exc

            if qrec.question_id in seen_qids:
                raise DatasetValidationError(
                    f"Duplicate question_id {qrec.question_id!r} at line {row_num} "
                    f"(first seen at line {seen_qids[qrec.question_id]}).",
                    details={"question_id": qrec.question_id, "line": row_num},
                )
            seen_qids[qrec.question_id] = row_num
            raw_records.append(qrec)

        if not raw_records:
            raise DatasetValidationError(f"Question CSV {csv_path.name} contains zero questions.")

        # Validate conversation turn sequences and return in chronological turn order per conversation
        threads = self.group_conversations(raw_records)
        ordered: list[QuestionRecord] = []
        for thread in threads:
            ordered.extend(thread.turns)
        return ordered

    def group_conversations(self, questions: list[QuestionRecord]) -> list[ConversationThread]:
        """Group questions by conversation_id, sort turns ascending, and verify contiguous 1..N turns."""
        grouped: dict[str, list[QuestionRecord]] = defaultdict(list)
        first_seen_order: list[str] = []
        for q in questions:
            if q.conversation_id not in grouped:
                first_seen_order.append(q.conversation_id)
            grouped[q.conversation_id].append(q)

        threads: list[ConversationThread] = []
        for cid in first_seen_order:
            sorted_turns = sorted(grouped[cid], key=lambda item: item.turn)
            try:
                thread = ConversationThread(conversation_id=cid, turns=sorted_turns)
            except ValidationError as exc:
                raise DatasetValidationError(
                    f"Invalid turn ordering in conversation {cid!r}.",
                    details={"conversation_id": cid, "errors": exc.errors()},
                ) from exc
            threads.append(thread)
        return threads
