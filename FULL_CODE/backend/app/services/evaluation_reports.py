"""Read-only EvalLab service serving stored Phase 1-6 evaluation reports without exposing paths or hidden data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.exceptions import ResourceNotFoundError


class EvaluationReportService:
    """Reads stored JSON/JSONL evaluation artifacts from reports_dir for the EvalLab dashboard."""

    def __init__(self, reports_dir: Path) -> None:
        self._reports_dir = reports_dir.resolve()

    def _read_json(self, filename: str) -> dict[str, Any] | None:
        p = self._reports_dir / filename
        if not p.is_file():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def _read_jsonl(self, filename: str) -> list[dict[str, Any]]:
        p = self._reports_dir / filename
        if not p.is_file():
            return []
        return [
            json.loads(line)
            for line in p.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def get_summary(self) -> dict[str, Any]:
        summary = self._read_json("phase6_summary.json")
        if summary is None:
            raise ResourceNotFoundError("Phase 6 evaluation summary report not found.")
        return {
            "summary": summary,
            "latency_profile": self._read_json("latency_profile.json"),
            "adversarial_results": self._read_json("adversarial_results.json"),
            "offline_readiness": self._read_json("offline_readiness.json"),
            "realitycheck_2_1": self._read_json("realitycheck_2_1_report.json"),
        }

    def list_runs(self) -> dict[str, Any]:
        runs: list[dict[str, Any]] = []
        r21 = self._read_json("realitycheck_2_1_report.json")
        if r21 is not None:
            dev21 = r21.get("official_dev_deterministic", {})
            fh21 = r21.get("frozen_heldout_deterministic", {})
            runs.append({
                "run_id": r21["run_id"],
                "phase": "realitycheck-2.1",
                "timestamp_utc": r21.get("timestamp_utc"),
                "official_dev_primary_score": dev21.get("primary_score"),
                "frozen_heldout_pass_rate": fh21.get("pass_rate"),
                "hallucinated_prices": fh21.get("hallucinated_prices", 0),
            })
        p6 = self._read_json("phase6_summary.json")
        if p6 is not None:
            runs.append({
                "run_id": p6["run_id"],
                "phase": "phase-6",
                "timestamp_utc": p6.get("timestamp_utc"),
                "git_commit": p6.get("git_commit"),
                "official_dev_primary_score": p6.get("official_dev_evaluation", {}).get("primary_score"),
                "generalization_pass_rate": p6.get("generalization_benchmark_150", {}).get("pass_rate"),
                "hallucinated_prices": p6.get("generalization_benchmark_150", {}).get("hallucinated_prices", 0),
            })
        for run_id, fname, phase_lbl in (
            ("dev-baseline", "baseline_dev_score.json", "phase-1-baseline"),
            ("dev-phase4", "realitycheck_phase4_dev_score.json", "phase-4-decision"),
            ("dev-phase5", "realitycheck_phase5_dev_score.json", "phase-5-factgate"),
        ):
            data = self._read_json(fname)
            if data is not None:
                runs.append({
                    "run_id": run_id,
                    "phase": phase_lbl,
                    "official_dev_primary_score": data.get("primary_score"),
                    "action_accuracy": data.get("components", {}).get("action_accuracy"),
                    "hallucinated_prices": data.get("components", {}).get("hallucinated_prices_total"),
                })
        return {"total_runs": len(runs), "runs": runs}

    def get_run(self, run_id: str) -> dict[str, Any]:
        # Whitelist known safe run IDs only — never allow arbitrary path traversal
        p6 = self._read_json("phase6_summary.json")
        if p6 is not None and run_id == p6.get("run_id"):
            return p6
        mapping = {
            "realitycheck-2_1-verification": "realitycheck_2_1_report.json",
            "dev-baseline": "baseline_dev_score.json",
            "dev-phase4": "realitycheck_phase4_dev_score.json",
            "dev-phase5": "realitycheck_phase5_dev_score.json",
            "phase5-suite": "phase5_evaluation.json",
            "phase4-suite": "phase4_evaluation.json",
        }
        fname = mapping.get(run_id)
        if fname is not None:
            data = self._read_json(fname)
            if data is not None:
                return {"run_id": run_id, "report": data}
        raise ResourceNotFoundError(f"Evaluation run '{run_id}' not found.")

    def get_comparison(self) -> dict[str, Any]:
        comp = self._read_json("baseline_comparison.json")
        if comp is None:
            raise ResourceNotFoundError("Baseline comparison report not found.")
        return comp

    def get_failures(self) -> dict[str, Any]:
        failures = self._read_jsonl("phase6_failures.jsonl")
        return {
            "total_failures": len(failures),
            "failures": failures,
        }
