"""SQLite repository for persistent customer feedback, aggregation, and review audit logs."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.exceptions import RealityCheckError, ResourceNotFoundError
from app.feedback.schemas import (
    FeedbackAuditEntry,
    FeedbackCategory,
    FeedbackCreateRequest,
    FeedbackRecord,
    FeedbackSentiment,
    FeedbackSessionItem,
    FeedbackStatsSummary,
    FeedbackStatus,
    FeedbackStatusUpdateRequest,
    MissingProductFrequency,
)

_FEEDBACK_DDL = """
CREATE TABLE IF NOT EXISTS customer_feedback (
    feedback_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    question_id TEXT,
    user_query TEXT NOT NULL,
    assistant_action TEXT NOT NULL,
    assistant_answer_excerpt TEXT NOT NULL DEFAULT '',
    reason_code TEXT,
    cited_product_ids_json TEXT NOT NULL DEFAULT '[]',
    cited_policy_sections_json TEXT NOT NULL DEFAULT '[]',
    sentiment TEXT NOT NULL CHECK (sentiment IN ('positive', 'negative')),
    category TEXT NOT NULL CHECK (category IN (
        'missing_product', 'incorrect_info', 'irrelevant_recommendation',
        'incorrect_price', 'incorrect_policy', 'other'
    )),
    requested_product_term TEXT,
    comment TEXT,
    status TEXT NOT NULL CHECK (status IN ('Pending', 'Under Review', 'Resolved', 'Rejected')),
    admin_notes TEXT,
    reviewed_by TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_unique_msg
    ON customer_feedback(conversation_id, message_id);
CREATE INDEX IF NOT EXISTS idx_feedback_status ON customer_feedback(status);
CREATE INDEX IF NOT EXISTS idx_feedback_category ON customer_feedback(category);
CREATE INDEX IF NOT EXISTS idx_feedback_sentiment ON customer_feedback(sentiment);
CREATE INDEX IF NOT EXISTS idx_feedback_created ON customer_feedback(created_at_utc DESC);

CREATE TABLE IF NOT EXISTS feedback_audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    feedback_id TEXT NOT NULL,
    previous_status TEXT NOT NULL,
    new_status TEXT NOT NULL,
    admin_notes TEXT,
    admin_username TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fb_audit_fid ON feedback_audit_log(feedback_id);
CREATE INDEX IF NOT EXISTS idx_fb_audit_ts ON feedback_audit_log(timestamp_utc DESC);
"""


class DuplicateFeedbackError(RealityCheckError):
    """Raised when customer feedback is submitted more than once for the same assistant message."""

    def __init__(self, conversation_id: str, message_id: str) -> None:
        super().__init__(
            "Feedback has already been recorded for this assistant message.",
            code="DUPLICATE_FEEDBACK",
            http_status=409,
            details={"conversation_id": conversation_id, "message_id": message_id},
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_record(row: sqlite3.Row) -> FeedbackRecord:
    return FeedbackRecord(
        feedback_id=str(row["feedback_id"]),
        conversation_id=str(row["conversation_id"]),
        message_id=str(row["message_id"]),
        question_id=row["question_id"],
        user_query=str(row["user_query"]),
        assistant_action=row["assistant_action"],
        assistant_answer_excerpt=str(row["assistant_answer_excerpt"] or ""),
        reason_code=row["reason_code"],
        cited_product_ids=json.loads(row["cited_product_ids_json"] or "[]"),
        cited_policy_sections=json.loads(row["cited_policy_sections_json"] or "[]"),
        sentiment=row["sentiment"],
        category=row["category"],
        requested_product_term=row["requested_product_term"],
        comment=row["comment"],
        status=row["status"],
        admin_notes=row["admin_notes"],
        reviewed_by=row["reviewed_by"],
        created_at_utc=str(row["created_at_utc"]),
        updated_at_utc=str(row["updated_at_utc"]),
    )


class FeedbackRepository:
    """Thread-safe parameterized SQLite repository for customer feedback."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._lock = threading.RLock()
        self._ensure_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _ensure_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(_FEEDBACK_DDL)
                conn.commit()
            finally:
                conn.close()

    def create_feedback(self, payload: FeedbackCreateRequest) -> FeedbackRecord:
        now = _utc_now_iso()
        feedback_id = f"FB-{uuid.uuid4().hex[:10].upper()}"
        with self._lock:
            conn = self._connect()
            try:
                try:
                    conn.execute(
                        """
                        INSERT INTO customer_feedback (
                            feedback_id, conversation_id, message_id, question_id, user_query,
                            assistant_action, assistant_answer_excerpt, reason_code,
                            cited_product_ids_json, cited_policy_sections_json,
                            sentiment, category, requested_product_term, comment,
                            status, admin_notes, reviewed_by, created_at_utc, updated_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', NULL, NULL, ?, ?)
                        """,
                        (
                            feedback_id,
                            payload.conversation_id,
                            payload.message_id,
                            payload.question_id,
                            payload.user_query,
                            payload.assistant_action,
                            payload.assistant_answer_excerpt,
                            payload.reason_code,
                            json.dumps(payload.cited_product_ids),
                            json.dumps(payload.cited_policy_sections),
                            payload.sentiment,
                            payload.category,
                            payload.requested_product_term,
                            payload.comment,
                            now,
                            now,
                        ),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as exc:
                    conn.rollback()
                    raise DuplicateFeedbackError(payload.conversation_id, payload.message_id) from exc

                row = conn.execute(
                    "SELECT * FROM customer_feedback WHERE feedback_id = ?",
                    (feedback_id,),
                ).fetchone()
                assert row is not None
                return _row_to_record(row)
            finally:
                conn.close()

    def list_for_conversation(self, conversation_id: str) -> list[FeedbackSessionItem]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT feedback_id, message_id, sentiment, category, status, requested_product_term, created_at_utc
                    FROM customer_feedback
                    WHERE conversation_id = ?
                    ORDER BY created_at_utc ASC
                    """,
                    (conversation_id,),
                ).fetchall()
            finally:
                conn.close()
        return [
            FeedbackSessionItem(
                feedback_id=str(r["feedback_id"]),
                message_id=str(r["message_id"]),
                sentiment=r["sentiment"],
                category=r["category"],
                status=r["status"],
                requested_product_term=r["requested_product_term"],
                created_at_utc=str(r["created_at_utc"]),
            )
            for r in rows
        ]

    def get_by_id(self, feedback_id: str) -> FeedbackRecord:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM customer_feedback WHERE feedback_id = ?",
                    (feedback_id,),
                ).fetchone()
            finally:
                conn.close()
        if row is None:
            raise ResourceNotFoundError(
                f"Feedback record {feedback_id!r} does not exist.",
                details={"feedback_id": feedback_id},
            )
        return _row_to_record(row)

    def list_feedback(
        self,
        *,
        limit: int = 25,
        offset: int = 0,
        status: FeedbackStatus | None = None,
        category: FeedbackCategory | None = None,
        sentiment: FeedbackSentiment | None = None,
        q: str | None = None,
    ) -> tuple[list[FeedbackRecord], int]:
        where_clauses: list[str] = []
        params: list[Any] = []

        if status is not None:
            where_clauses.append("status = ?")
            params.append(status)
        if category is not None:
            where_clauses.append("category = ?")
            params.append(category)
        if sentiment is not None:
            where_clauses.append("sentiment = ?")
            params.append(sentiment)
        if q and q.strip():
            like = f"%{q.strip()}%"
            where_clauses.append(
                "(user_query LIKE ? OR COALESCE(requested_product_term, '') LIKE ? OR "
                "COALESCE(comment, '') LIKE ? OR COALESCE(cited_product_ids_json, '') LIKE ? OR "
                "feedback_id LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        with self._lock:
            conn = self._connect()
            try:
                total = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM customer_feedback {where_sql}",
                        tuple(params),
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"SELECT * FROM customer_feedback {where_sql} "
                    "ORDER BY created_at_utc DESC LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                ).fetchall()
            finally:
                conn.close()
        return [_row_to_record(r) for r in rows], total

    def get_summary(self) -> FeedbackStatsSummary:
        with self._lock:
            conn = self._connect()
            try:
                agg = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_feedback,
                        COALESCE(SUM(CASE WHEN sentiment = 'positive' THEN 1 ELSE 0 END), 0) AS positive_count,
                        COALESCE(SUM(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END), 0) AS negative_count,
                        COALESCE(SUM(CASE WHEN category = 'missing_product' THEN 1 ELSE 0 END), 0) AS missing_product_count,
                        COALESCE(SUM(CASE WHEN category IN (
                            'incorrect_info', 'irrelevant_recommendation', 'incorrect_price', 'incorrect_policy'
                        ) THEN 1 ELSE 0 END), 0) AS incorrect_answer_count,
                        COALESCE(SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END), 0) AS pending_count,
                        COALESCE(SUM(CASE WHEN status = 'Under Review' THEN 1 ELSE 0 END), 0) AS under_review_count,
                        COALESCE(SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END), 0) AS resolved_count,
                        COALESCE(SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END), 0) AS rejected_count
                    FROM customer_feedback
                    """
                ).fetchone()

                top_rows = conn.execute(
                    """
                    SELECT
                        MIN(TRIM(COALESCE(requested_product_term, user_query))) AS requested_term,
                        COUNT(*) AS request_count,
                        SUM(CASE WHEN status IN ('Pending', 'Under Review') THEN 1 ELSE 0 END) AS pending_count,
                        MAX(created_at_utc) AS latest_requested_at_utc
                    FROM customer_feedback
                    WHERE category = 'missing_product'
                      AND TRIM(COALESCE(requested_product_term, user_query)) != ''
                    GROUP BY LOWER(TRIM(COALESCE(requested_product_term, user_query)))
                    ORDER BY request_count DESC, latest_requested_at_utc DESC
                    LIMIT 15
                    """
                ).fetchall()
            finally:
                conn.close()

        top_missing = [
            MissingProductFrequency(
                requested_term=str(r["requested_term"]),
                request_count=int(r["request_count"]),
                pending_count=int(r["pending_count"]),
                latest_requested_at_utc=str(r["latest_requested_at_utc"]),
            )
            for r in top_rows
        ]
        return FeedbackStatsSummary(
            total_feedback=int(agg["total_feedback"]),
            positive_count=int(agg["positive_count"]),
            negative_count=int(agg["negative_count"]),
            missing_product_count=int(agg["missing_product_count"]),
            incorrect_answer_count=int(agg["incorrect_answer_count"]),
            pending_count=int(agg["pending_count"]),
            under_review_count=int(agg["under_review_count"]),
            resolved_count=int(agg["resolved_count"]),
            rejected_count=int(agg["rejected_count"]),
            top_missing_products=top_missing,
        )

    def update_status(
        self,
        feedback_id: str,
        payload: FeedbackStatusUpdateRequest,
        *,
        admin_username: str,
    ) -> FeedbackRecord:
        now = _utc_now_iso()
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT * FROM customer_feedback WHERE feedback_id = ?",
                    (feedback_id,),
                ).fetchone()
                if existing is None:
                    raise ResourceNotFoundError(
                        f"Feedback record {feedback_id!r} does not exist.",
                        details={"feedback_id": feedback_id},
                    )
                prev_status = str(existing["status"])
                notes = payload.admin_notes if payload.admin_notes is not None else existing["admin_notes"]
                conn.execute(
                    """
                    UPDATE customer_feedback
                    SET status = ?, admin_notes = ?, reviewed_by = ?, updated_at_utc = ?
                    WHERE feedback_id = ?
                    """,
                    (payload.status, notes, admin_username, now, feedback_id),
                )
                conn.execute(
                    """
                    INSERT INTO feedback_audit_log (
                        feedback_id, previous_status, new_status, admin_notes, admin_username, timestamp_utc
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (feedback_id, prev_status, payload.status, notes, admin_username, now),
                )
                conn.commit()
                updated = conn.execute(
                    "SELECT * FROM customer_feedback WHERE feedback_id = ?",
                    (feedback_id,),
                ).fetchone()
                assert updated is not None
                return _row_to_record(updated)
            finally:
                conn.close()

    def list_audit_entries(self, *, limit: int = 50, offset: int = 0) -> tuple[list[FeedbackAuditEntry], int]:
        with self._lock:
            conn = self._connect()
            try:
                total = int(conn.execute("SELECT COUNT(*) FROM feedback_audit_log").fetchone()[0])
                rows = conn.execute(
                    "SELECT * FROM feedback_audit_log ORDER BY audit_id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            finally:
                conn.close()
        items = [
            FeedbackAuditEntry(
                audit_id=int(r["audit_id"]),
                feedback_id=str(r["feedback_id"]),
                previous_status=r["previous_status"],
                new_status=r["new_status"],
                admin_notes=r["admin_notes"],
                admin_username=str(r["admin_username"]),
                timestamp_utc=str(r["timestamp_utc"]),
            )
            for r in rows
        ]
        return items, total
