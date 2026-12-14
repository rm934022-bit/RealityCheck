#!/usr/bin/env python3
"""RealityCheck 2.0 — Repeatable Official Dataset Preparation & SQLite Build Script.

Usage (from FULL_CODE/):
    python scripts/prepare_data.py [--data-dir data] [--db-path storage/realitycheck.db]
                                   [--reports-dir evaluation/reports]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import resolve_safe_path  # noqa: E402
from app.core.exceptions import RealityCheckError  # noqa: E402
from app.services.data_preparation import DataPreparationPipeline  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate official Saffron Retail Group dataset, build SQLite DB, and generate profile reports."
    )
    parser.add_argument(
        "--data-dir",
        default=str(FULL_CODE_ROOT / "data"),
        help="Path to official data directory (default: FULL_CODE/data)",
    )
    parser.add_argument(
        "--db-path",
        default=str(FULL_CODE_ROOT / "storage" / "realitycheck.db"),
        help="Target SQLite database path (default: FULL_CODE/storage/realitycheck.db)",
    )
    parser.add_argument(
        "--reports-dir",
        default=str(FULL_CODE_ROOT / "evaluation" / "reports"),
        help="Directory for validation and profiling reports (default: FULL_CODE/evaluation/reports)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    data_dir = resolve_safe_path(args.data_dir, base_dir=FULL_CODE_ROOT)
    db_path = resolve_safe_path(args.db_path, base_dir=FULL_CODE_ROOT)
    reports_dir = resolve_safe_path(args.reports_dir, base_dir=FULL_CODE_ROOT)

    pipeline = DataPreparationPipeline(
        data_dir=data_dir,
        db_path=db_path,
        reports_dir=reports_dir,
        require_csv_jsonl_equivalence=True,
    )
    try:
        summary = pipeline.run()
    except RealityCheckError as exc:
        print(
            f"ERROR [{exc.code}]: {exc.message}\nDetails: {json.dumps(exc.details, indent=2)}",
            file=sys.stderr,
        )
        return 1

    print("=" * 68)
    print("RealityCheck 2.0 — Official Dataset Preparation Complete")
    print("=" * 68)
    print(f"SQLite Database          : {summary.db_path}")
    print(f"Products Imported        : {summary.product_count:,}")
    print(f"Structured Attributes    : {summary.attribute_row_count:,} keys ({summary.attribute_item_row_count:,} list items)")
    print(f"CSV == JSONL Equivalent  : {summary.csv_jsonl_equivalent}")
    print(f"Policy Sections          : {summary.policy_parent_count} parent sections, {summary.policy_subsection_count} subsections")
    print(f"Validated Questions      : {summary.dev_question_count} dev, {summary.test_question_count} test")
    print("Reports Written          :")
    for label, rpath in summary.reports_written.items():
        print(f"  - {label}: {rpath}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
