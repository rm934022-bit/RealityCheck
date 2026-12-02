from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import faiss
import numpy as np

from backend.app.core.config import get_settings
from backend.app.db.database import get_connection, row_to_product_dict, utc_now_iso
from backend.app.retrieval.embeddings import BaseEmbedder, get_embedder


def build_product_embedding_text(product: Dict[str, Any]) -> str:
    attrs = product.get("attributes") or {}
    attrs_str = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in attrs.items())
    sizes = ", ".join(product.get("size_options") or [])
    parts = [
        product["title"],
        f"Brand: {product['brand']}",
        f"Category: {product['category']}" + (f" / {product['subcategory']}" if product.get("subcategory") else ""),
        f"Color: {product['color']}" if product.get("color") else "",
        f"Material: {product['material']}" if product.get("material") else "",
        f"Sizes: {sizes}" if sizes else "",
        product["description"],
        f"Specifications: {attrs_str}" if attrs_str else "",
    ]
    return ". ".join(p for p in parts if p)


def build_policy_embedding_text(row: Dict[str, Any]) -> str:
    applies = ", ".join(json.loads(row.get("applies_to_json") or "[]"))
    return (
        f"{row['policy_name']} — {row['title']} ({row['section_id']}). "
        f"Applies to: {applies}. {row['content']}"
    )


def build_faiss_indexes(
    db_path: Optional[Path] = None,
    product_index_path: Optional[Path] = None,
    product_id_map_path: Optional[Path] = None,
    policy_index_path: Optional[Path] = None,
    policy_id_map_path: Optional[Path] = None,
    embedder: Optional[BaseEmbedder] = None,
) -> Dict[str, Any]:
    """Build and persist FAISS IP indexes for products and policy sections."""
    settings = get_settings()
    resolved_db = db_path or settings.resolve_path(settings.sqlite_db_path)
    prod_idx_p = product_index_path or settings.resolve_path(settings.faiss_index_path)
    prod_map_p = product_id_map_path or settings.resolve_path(settings.faiss_id_map_path)
    pol_idx_p = policy_index_path or settings.resolve_path(settings.policy_faiss_index_path)
    pol_map_p = policy_id_map_path or settings.resolve_path(settings.policy_faiss_id_map_path)

    active_embedder = embedder or get_embedder()

    with get_connection(resolved_db) as conn:
        prod_rows = conn.execute("SELECT * FROM products ORDER BY rowid_seq ASC").fetchall()
        pol_rows = conn.execute("SELECT * FROM policy_sections ORDER BY section_id ASC").fetchall()

    products = [row_to_product_dict(r) for r in prod_rows]
    policies = [dict(r) for r in pol_rows]

    prod_texts = [build_product_embedding_text(p) for p in products]
    prod_ids = [p["id"] for p in products]
    prod_vectors = active_embedder.encode(prod_texts)
    if prod_vectors.shape[0] == 0:
        prod_vectors = np.zeros((0, active_embedder.dimension), dtype=np.float32)

    prod_index = faiss.IndexFlatIP(active_embedder.dimension)
    if prod_vectors.shape[0] > 0:
        prod_index.add(prod_vectors)

    prod_idx_p.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(prod_index, str(prod_idx_p))
    prod_map_p.write_text(
        json.dumps(
            {"model": active_embedder.model_name, "dimension": active_embedder.dimension, "ids": prod_ids},
            indent=2,
        ),
        encoding="utf-8",
    )

    pol_texts = [build_policy_embedding_text(p) for p in policies]
    pol_ids = [p["section_id"] for p in policies]
    pol_vectors = active_embedder.encode(pol_texts)
    if pol_vectors.shape[0] == 0:
        pol_vectors = np.zeros((0, active_embedder.dimension), dtype=np.float32)

    pol_index = faiss.IndexFlatIP(active_embedder.dimension)
    if pol_vectors.shape[0] > 0:
        pol_index.add(pol_vectors)

    pol_idx_p.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(pol_index, str(pol_idx_p))
    pol_map_p.write_text(
        json.dumps(
            {"model": active_embedder.model_name, "dimension": active_embedder.dimension, "ids": pol_ids},
            indent=2,
        ),
        encoding="utf-8",
    )

    with get_connection(resolved_db) as conn:
        conn.execute(
            """
            INSERT INTO dataset_metadata (key, value, updated_at)
            VALUES ('embedding_model', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
            """,
            (active_embedder.model_name, utc_now_iso()),
        )

    return {
        "status": "ok",
        "embedding_model": active_embedder.model_name,
        "dimension": active_embedder.dimension,
        "product_vectors": len(prod_ids),
        "policy_vectors": len(pol_ids),
        "product_index_path": str(prod_idx_p),
        "policy_index_path": str(pol_idx_p),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build FAISS indexes for RealityCheck")
    parser.add_argument("--db", type=str, default=None, help="SQLite database path")
    args = parser.parse_args()
    res = build_faiss_indexes(db_path=Path(args.db) if args.db else None)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
