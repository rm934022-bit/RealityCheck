"""SubmissionSerializer converting verified responses into exact official SubmissionRecord payloads."""

from __future__ import annotations

from app.schemas.submission import FinalAction, StatedFact, StatedPrice, SubmissionRecord


class SubmissionSerializer:
    """Serializes verified assistant responses into the exact official R3 submission contract."""

    @staticmethod
    def serialize(
        *,
        question_id: str,
        action: FinalAction,
        answer_text: str,
        cited_product_ids: list[str],
        cited_policy_sections: list[str],
        stated_prices: list[StatedPrice],
        stated_facts: list[StatedFact],
        latency_ms: float,
        tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> SubmissionRecord:
        return SubmissionRecord(
            question_id=question_id.strip(),
            action=action,
            answer_text=answer_text,
            cited_product_ids=list(dict.fromkeys(cited_product_ids)),
            cited_policy_sections=list(dict.fromkeys(cited_policy_sections)),
            stated_prices=stated_prices,
            stated_facts=stated_facts,
            latency_ms=round(max(0.0, float(latency_ms)), 3),
            tokens_in=int(tokens_in),
            tokens_out=int(tokens_out),
        )
