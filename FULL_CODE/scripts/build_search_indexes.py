#!/usr/bin/env python3
"""Build SQLite FTS5 and FAISS semantic vector indexes for products and policies.

Usage (from FULL_CODE/):
    python scripts/build_search_indexes.py [--force] [--model all-MiniLM-L6-v2]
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
from app.retrieval.lexical_search import LexicalSearchEngine  # noqa: E402
from app.retrieval.lexicon import CatalogueLexicon  # noqa: E402
from app.retrieval.policy_retrieval import POLICY_TOPIC_INDEX_ALIASES  # noqa: E402
from app.retrieval.semantic_search import SemanticSearchEngine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build FTS5 and FAISS search indexes.")
    parser.add_argument("--db-path", default=str(FULL_CODE_ROOT / "storage" / "realitycheck.db"))
    parser.add_argument("--indexes-dir", default=str(FULL_CODE_ROOT / "storage" / "indexes"))
    parser.add_argument("--models-dir", default=str(FULL_CODE_ROOT / "models"))
    parser.add_argument("--model", default="all-MiniLM-L6-v2")
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--force", action="store_true", help="Force full index rebuild even if manifests match.")
    args = parser.parse_args(argv)

    db_path = resolve_safe_path(args.db_path, base_dir=FULL_CODE_ROOT)
    indexes_dir = resolve_safe_path(args.indexes_dir, base_dir=FULL_CODE_ROOT)
    models_dir = resolve_safe_path(args.models_dir, base_dir=FULL_CODE_ROOT)

    # 1. Lexicon summary
    t_lex0 = time.perf_counter()
    lexicon = CatalogueLexicon.build_from_sqlite(db_path)
    lex_ms = round((time.perf_counter() - t_lex0) * 1000.0, 2)
    indexes_dir.mkdir(parents=True, exist_ok=True)
    lex_out = indexes_dir / "lexicon_summary.json"
    lex_summary = lexicon.to_summary_dict()
    lex_summary["build_duration_ms"] = lex_ms
    lex_out.write_text(json.dumps(lex_summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 2. SQLite FTS5 Index
    t_fts0 = time.perf_counter()
    lexical = LexicalSearchEngine(db_path, indexes_dir)
    fts_counts = lexical.ensure_built(
        force_rebuild=args.force,
        policy_topic_aliases=POLICY_TOPIC_INDEX_ALIASES,
    )
    fts_ms = round((time.perf_counter() - t_fts0) * 1000.0, 2)
    fts_bytes = lexical.fts_db_path.stat().st_size if lexical.fts_db_path.is_file() else 0

    # 3. FAISS Semantic Indexes (Products + Policies)
    semantic = SemanticSearchEngine(
        db_path=db_path,
        indexes_dir=indexes_dir,
        models_dir=models_dir,
        model_name=args.model,
    )
    model_info = semantic.provider.load_if_available()

    print("=" * 68)
    print("RealityCheck 2.0 — Search Index Build Report")
    print("=" * 68)
    print(f"Lexicon Build            : {lex_ms} ms ({lexicon.stats()['product_lines']} product lines)")
    print(f"FTS5 Available           : {lexical.fts5_available}")
    print(f"FTS5 Build / Verify      : {fts_ms} ms ({fts_counts['products_fts_count']} products, {fts_counts['policies_fts_count']} policy rows, {fts_bytes:,} bytes)")
    print(f"Embedding Model Available: {model_info.available} ({model_info.model_id} @ {model_info.revision[:10]})")

    if not model_info.available:
        print(f"WARNING: Semantic index skipped ({model_info.unavailable_reason}). Lexical + Fuzzy mode active.")
        return 0

    print(f"Model Load Duration      : {model_info.load_time_ms} ms (dim={model_info.dimension}, device={model_info.device}, licence={model_info.licence})")
    sem_result = semantic.build_indexes(force_rebuild=args.force, batch_size=args.batch_size)
    p_man = sem_result["products_manifest"]
    pol_man = sem_result["policies_manifest"]
    print(f"FAISS Rebuilt            : {sem_result['rebuilt']}")
    print(f"Products FAISS Index     : {p_man['vector_count']} vectors x {p_man['vector_dimension']}d | build={p_man['build_duration_ms']} ms | size={p_man['index_size_bytes']:,} bytes")
    print(f"Policies FAISS Index     : {pol_man['vector_count']} vectors x {pol_man['vector_dimension']}d | build={pol_man['build_duration_ms']} ms | size={pol_man['index_size_bytes']:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
