#!/usr/bin/env python3
"""Build and inspect the catalogue-derived lexicon from storage/realitycheck.db.

Usage (from FULL_CODE/):
    python scripts/build_lexicon.py [--db-path storage/realitycheck.db] [--out storage/indexes/lexicon_summary.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import resolve_safe_path  # noqa: E402
from app.retrieval.lexicon import CatalogueLexicon  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build catalogue-derived searchable lexicon.")
    parser.add_argument("--db-path", default=str(FULL_CODE_ROOT / "storage" / "realitycheck.db"))
    parser.add_argument("--out", default=str(FULL_CODE_ROOT / "storage" / "indexes" / "lexicon_summary.json"))
    args = parser.parse_args(argv)

    db_path = resolve_safe_path(args.db_path, base_dir=FULL_CODE_ROOT)
    out_path = resolve_safe_path(args.out, base_dir=FULL_CODE_ROOT)

    t0 = time.perf_counter()
    lexicon = CatalogueLexicon.build_from_sqlite(db_path)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary = lexicon.to_summary_dict()
    summary["build_duration_ms"] = elapsed_ms
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    st = lexicon.stats()
    print("=" * 68)
    print(f"RealityCheck 2.0 — Catalogue Lexicon Built in {elapsed_ms} ms")
    print("=" * 68)
    for k, v in st.items():
        print(f"  {k:32s}: {v:,}")
    print(f"Summary saved to: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
