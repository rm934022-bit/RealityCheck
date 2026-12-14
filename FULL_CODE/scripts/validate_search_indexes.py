#!/usr/bin/env python3
"""Validate persisted FTS5 and FAISS search indexes and measure cold/warm retrieval latency.

Usage (from FULL_CODE/):
    python scripts/validate_search_indexes.py
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import resolve_safe_path  # noqa: E402
from app.retrieval import RetrievalService  # noqa: E402
from app.retrieval.contracts import PolicyRetrievalQuery, RetrievalQuery  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate persisted FTS5 and FAISS search indexes.")
    parser.add_argument("--db-path", default=str(FULL_CODE_ROOT / "storage" / "realitycheck.db"))
    parser.add_argument("--indexes-dir", default=str(FULL_CODE_ROOT / "storage" / "indexes"))
    parser.add_argument("--models-dir", default=str(FULL_CODE_ROOT / "models"))
    parser.add_argument("--model", default="all-MiniLM-L6-v2")
    args = parser.parse_args(argv)

    db_path = resolve_safe_path(args.db_path, base_dir=FULL_CODE_ROOT)
    indexes_dir = resolve_safe_path(args.indexes_dir, base_dir=FULL_CODE_ROOT)
    models_dir = resolve_safe_path(args.models_dir, base_dir=FULL_CODE_ROOT)

    t_cold0 = time.perf_counter()
    service = RetrievalService(
        db_path=db_path,
        indexes_dir=indexes_dir,
        models_dir=models_dir,
        embedding_model_name=args.model,
    )
    status = service.status()
    cold_res = service.retrieve_products(RetrievalQuery(query="65W charger", limit=5))
    cold_total_ms = round((time.perf_counter() - t_cold0) * 1000.0, 2)

    if not status.fts5_available or status.product_fts5_indexed != 5000:
        print(f"ERROR: FTS5 validation failed: {status.model_dump()}", file=sys.stderr)
        return 1
    if not status.semantic_available:
        print(f"ERROR: Semantic FAISS validation failed: {status.embedding_model}", file=sys.stderr)
        return 1

    warm_res = service.retrieve_products(RetrievalQuery(query="ironnest ripple flex blue yoga mat", limit=5))
    pol_res = service.retrieve_policies(PolicyRetrievalQuery(query="earbuds seal opened return", limit=3))

    print("=" * 68)
    print("RealityCheck 2.0 — Search Index Validation & Cold/Warm Smoke Check")
    print("=" * 68)
    print(f"Active Retrieval Mode    : {status.active_retrieval_mode}")
    print(f"FTS5 Indexed             : {status.product_fts5_indexed} products, {status.policy_fts5_indexed} policy sections")
    print(f"FAISS Manifests Valid    : products={status.product_faiss_manifest is not None}, policies={status.policy_faiss_manifest is not None}")
    print(f"Cold Init + First Query  : {cold_total_ms} ms (query latency={cold_res.latency_ms} ms, eligible={cold_res.eligible_candidate_count})")
    print(f"Warm Product Query       : {warm_res.latency_ms} ms | top1={warm_res.ranked_candidates[0].product_id if warm_res.ranked_candidates else None}")
    print(f"Warm Policy Query        : {pol_res.latency_ms} ms | top1={pol_res.candidates[0].section_id if pol_res.candidates else None}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
