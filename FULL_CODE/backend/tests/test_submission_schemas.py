"""Tests for official response contract schemas and compatibility with evaluate.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.submission import (
    FinalAction,
    StatedFact,
    StatedPrice,
    SubmissionBatch,
    SubmissionRecord,
)


def _load_official_evaluator_module():
    eval_path = Path(__file__).resolve().parents[2] / "evaluate.py"
    spec = importlib.util.spec_from_file_location("official_evaluate", eval_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_submission_record_preserves_exact_fact_types_and_validates_with_official_evaluator() -> None:
    record = SubmissionRecord(
        question_id="Q-YZLP9KRR",
        action=FinalAction.ANSWER,
        answer_text="Chargit QuillBolt Wired Earphones USB-C - Red (SKU-LIF2LAV2) is ₹249 and in stock.",
        cited_product_ids=["SKU-LIF2LAV2"],
        cited_policy_sections=["3.1"],
        stated_prices=[StatedPrice(product_id="SKU-LIF2LAV2", price_inr=249)],
        stated_facts=[
            StatedFact(product_id="SKU-LIF2LAV2", field="stock_status", value="in_stock"),
            StatedFact(product_id="SKU-LIF2LAV2", field="has_mic", value=True),
            StatedFact(product_id="SKU-LIF2LAV2", field="noise_cancellation", value=False),
            StatedFact(product_id="SKU-LIF2LAV2", field="warranty_months", value=12),
            StatedFact(product_id="SKU-LIF2LAV2", field="cable_length_m", value=1.2),
            StatedFact(product_id="SKU-LIF2LAV2", field="sizes", value=["S", "M"]),
        ],
        latency_ms=12.5,
        tokens_in=0,
        tokens_out=0,
    )

    facts_by_field = {f.field: f.value for f in record.stated_facts}
    assert type(facts_by_field["has_mic"]) is bool and facts_by_field["has_mic"] is True
    assert type(facts_by_field["noise_cancellation"]) is bool and facts_by_field["noise_cancellation"] is False
    assert type(facts_by_field["warranty_months"]) is int and facts_by_field["warranty_months"] == 12
    assert type(facts_by_field["cable_length_m"]) is float and facts_by_field["cable_length_m"] == 1.2
    assert facts_by_field["sizes"] == ["S", "M"]

    batch = SubmissionBatch(records=[record])
    jsonl_output = batch.to_jsonl()
    reparsed = SubmissionBatch.from_jsonl_text(jsonl_output)
    assert len(reparsed.records) == 1

    # Verify official evaluate.py accepts serialized lines without FormatError
    official_eval = _load_official_evaluator_module()
    import json

    rows = [(idx, json.loads(line)) for idx, line in enumerate(jsonl_output.splitlines(), start=1)]
    validated_map = official_eval.validate_submission(rows)
    assert "Q-YZLP9KRR" in validated_map


def test_submission_schema_rejects_invalid_actions_duplicates_and_bad_types() -> None:
    valid_payload = {
        "question_id": "Q-TEST0001",
        "action": "refuse",
        "answer_text": "I don't have that.",
        "cited_product_ids": [],
        "cited_policy_sections": [],
        "stated_prices": [],
        "stated_facts": [],
        "latency_ms": 1.0,
        "tokens_in": 0,
        "tokens_out": 0,
    }

    # Unpermitted action
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "action": "escalate"})

    # Leading/trailing whitespace in question_id
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "question_id": " Q-TEST0001 "})

    # Negative latency or tokens, or non-integer tokens, or boolean tokens
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "latency_ms": -0.1})
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "tokens_in": -1})
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "tokens_out": 1.5})
    with pytest.raises(ValidationError):
        SubmissionRecord.model_validate({**valid_payload, "tokens_in": True})

    # Dict value in stated_facts (forbidden by evaluate.py)
    with pytest.raises(ValidationError):
        StatedFact(product_id="SKU-1", field="attributes", value={"nested": 1})

    # Duplicate question_id in batch
    rec1 = SubmissionRecord.model_validate(valid_payload)
    rec2 = SubmissionRecord.model_validate(valid_payload)
    with pytest.raises(ValidationError, match="Duplicate question_id"):
        SubmissionBatch(records=[rec1, rec2])


def test_official_sample_submission_and_baseline_predictions_conform() -> None:
    full_code_dir = Path(__file__).resolve().parents[2]
    sample_text = (full_code_dir / "sample_submission.jsonl").read_text(encoding="utf-8")
    sample_batch = SubmissionBatch.from_jsonl_text(sample_text)
    assert len(sample_batch.records) == 150

    baseline_dev_path = full_code_dir / "evaluation" / "reports" / "baseline_dev_predictions.jsonl"
    if baseline_dev_path.is_file():
        dev_batch = SubmissionBatch.from_jsonl_text(baseline_dev_path.read_text(encoding="utf-8"))
        assert len(dev_batch.records) == 40
