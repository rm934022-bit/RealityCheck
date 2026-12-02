"""
Evaluation CLI & Organiser Harness Bridge for RealityCheck (ZENITH'26 RT-03).

Usage:
    python -m evaluation.evaluate_adapter
    python -m evaluation.evaluate_adapter --suite evaluation/dev_test_cases.json

When the organiser-provided `evaluation/evaluate.py` and 150-question dataset are placed
in the workspace, this module delegates or converts predictions into the expected format
without fabricating any unmeasured scores.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Optional

from backend.app.core.config import ROOT_DIR
from backend.app.evaluation.runner import run_evaluation_suite
from backend.app.pipeline import ShoppingAssistantPipeline


def run_cli(suite_path: Optional[Path] = None) -> int:
    official_eval = ROOT_DIR / "evaluation" / "evaluate.py"
    if official_eval.exists() and suite_path is None:
        spec = importlib.util.spec_from_file_location("organiser_evaluate", official_eval)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "main"):
                return int(mod.main() or 0)

    pipeline = ShoppingAssistantPipeline()
    result = run_evaluation_suite(pipeline=pipeline, suite_path=suite_path)
    print(json.dumps({"run_id": result["run_id"], "suite": result["suite_label"], "metrics": result["metrics"]}, indent=2))
    failed = [r for r in result["results"] if not r["passed"]]
    if failed:
        print(f"\nFailed cases ({len(failed)}):", file=sys.stderr)
        for item in failed:
            print(f"  - {item['id']} ({item['category']}): expected {item['expected_response_type']}, got {item['actual_response_type']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run RealityCheck evaluation suite")
    parser.add_argument("--suite", type=str, default=None, help="Path to JSON test suite")
    args = parser.parse_args()
    raise SystemExit(run_cli(Path(args.suite) if args.suite else None))
