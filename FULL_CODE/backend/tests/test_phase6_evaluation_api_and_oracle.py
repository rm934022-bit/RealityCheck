"""Phase 6 tests for EvalLab read-only evaluation endpoints and IndependentFactualOracle."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_evallab_evaluation_endpoints_read_stored_reports(isolated_settings: Settings) -> None:
    full_code_dir = Path(__file__).resolve().parents[2]
    cfg = isolated_settings.model_copy(update={"reports_dir": full_code_dir / "evaluation" / "reports"})
    app = create_app(cfg)
    client = TestClient(app)

    s = client.get("/api/v1/evaluation/summary")
    assert s.status_code == 200
    s_body = s.json()
    assert s_body["summary"]["official_dev_evaluation"]["primary_score"] == 1.0
    assert s_body["summary"]["generalization_benchmark_150"]["total_cases"] == 150
    assert s_body["offline_readiness"]["offline_verified"] is True

    runs = client.get("/api/v1/evaluation/runs")
    assert runs.status_code == 200
    assert runs.json()["total_runs"] >= 4
    latest_id = runs.json()["runs"][0]["run_id"]

    r_detail = client.get(f"/api/v1/evaluation/runs/{latest_id}")
    assert r_detail.status_code == 200
    assert r_detail.json()["run_id"] == latest_id

    r_missing = client.get("/api/v1/evaluation/runs/unknown-run-id")
    assert r_missing.status_code == 404

    comp = client.get("/api/v1/evaluation/comparison")
    assert comp.status_code == 200
    assert len(comp.json()["systems"]) == 3

    fails = client.get("/api/v1/evaluation/failures")
    assert fails.status_code == 200
    assert "total_failures" in fails.json()


def test_independent_factual_oracle_catches_errors(isolated_official_db: Path) -> None:
    eval_dir = Path(__file__).resolve().parents[2] / "evaluation"
    if str(eval_dir) not in sys.path:
        sys.path.insert(0, str(eval_dir))
    from factual_oracle import IndependentFactualOracle

    full_code_dir = Path(__file__).resolve().parents[2]
    oracle = IndependentFactualOracle(
        db_path=isolated_official_db,
        policy_md_path=full_code_dir / "data" / "policy.md",
    )

    # Clean record -> passes
    ok_res = oracle.audit(
        record={
            "action": "answer",
            "answer_text": "Boltek AmberFit 900 (SKU-JRA5EIMA) costs ₹549.",
            "cited_product_ids": ["SKU-JRA5EIMA"],
            "cited_policy_sections": [],
            "stated_prices": [{"product_id": "SKU-JRA5EIMA", "price_inr": 549}],
            "stated_facts": [{"product_id": "SKU-JRA5EIMA", "field": "warranty_months", "value": 6}],
        }
    )
    assert ok_res.passed is True
    assert ok_res.hallucinated_prices == 0

    # Hallucinated free-text rupee token + wrong stated_price -> caught by oracle
    bad_res = oracle.audit(
        record={
            "action": "answer",
            "answer_text": "Boltek AmberFit 900 (SKU-JRA5EIMA) costs ₹9999.",
            "cited_product_ids": ["SKU-JRA5EIMA"],
            "cited_policy_sections": [],
            "stated_prices": [{"product_id": "SKU-JRA5EIMA", "price_inr": 8888}],
            "stated_facts": [],
        }
    )
    assert bad_res.passed is False
    assert bad_res.hallucinated_prices == 2
