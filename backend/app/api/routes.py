from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from backend.app.core.config import get_settings
from backend.app.db.database import get_connection, init_db, row_to_product_dict
from backend.app.db.schemas import ChatRequest, ChatResponse, PolicySectionRecord
from backend.app.evaluation.runner import get_latest_eval_run, load_test_cases, run_evaluation_suite
from backend.app.ingestion.ingest import ingest_dataset
from backend.app.pipeline import ShoppingAssistantPipeline

router = APIRouter(prefix="/api")

_PIPELINE: Optional[ShoppingAssistantPipeline] = None
_INITIALIZED: bool = False


def ensure_runtime_initialized() -> None:
    """Ensure SQLite database and vector index exist (auto-seeds /tmp on Vercel cold starts)."""
    global _INITIALIZED
    if _INITIALIZED:
        return
    settings = get_settings()
    db_path = settings.resolve_path(settings.sqlite_db_path)
    init_db(db_path)
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        ingest_dataset(
            source_dir=settings.resolve_path(settings.data_dir),
            db_path=db_path,
            mapping_path=settings.resolve_path(settings.schema_mapping_path),
        )
    _INITIALIZED = True


def get_pipeline() -> ShoppingAssistantPipeline:
    global _PIPELINE
    if _PIPELINE is None:
        ensure_runtime_initialized()
        _PIPELINE = ShoppingAssistantPipeline()
        _PIPELINE.retriever.ensure_indexes_loaded()
    return _PIPELINE


def set_pipeline(pipeline: Optional[ShoppingAssistantPipeline]) -> None:
    global _PIPELINE, _INITIALIZED
    _PIPELINE = pipeline
    if pipeline is not None:
        _INITIALIZED = True


@router.get("/health")
def health_check() -> Dict[str, Any]:
    settings = get_settings()
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        meta_rows = conn.execute("SELECT key, value FROM dataset_metadata").fetchall()
        prod_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        pol_count = conn.execute("SELECT COUNT(*) FROM policy_sections").fetchone()[0]
    meta = {r["key"]: r["value"] for r in meta_rows}
    return {
        "status": "ok",
        "project": "RealityCheck",
        "competition": "ZENITH'26",
        "problem_id": "RT-03",
        "dataset_source": meta.get("dataset_source", "SYNTHETIC_DEV_DATASET"),
        "is_synthetic": meta.get("is_synthetic", "true") == "true",
        "policy_label": meta.get("policy_label", "DEMONSTRATION_POLICY"),
        "is_demonstration_policy": meta.get("is_demonstration_policy", "true") == "true",
        "product_count": int(prod_count),
        "policy_section_count": int(pol_count),
        "embedding_model": meta.get("embedding_model", settings.embedding_model_name),
        "llm_adapter": settings.llm_adapter,
    }


@router.get("/products")
def list_products(
    q: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    min_price: Optional[float] = Query(default=None, ge=0),
    max_price: Optional[float] = Query(default=None, ge=0),
    in_stock: Optional[bool] = Query(default=None),
    color: Optional[str] = Query(default=None),
    material: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    size: Optional[str] = Query(default=None),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    sort: str = Query(default="featured"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
) -> Dict[str, Any]:
    pipeline = get_pipeline()
    clauses: List[str] = []
    params: List[Any] = []

    if q and q.strip():
        like_q = f"%{q.strip()}%"
        clauses.append(
            "(LOWER(title) LIKE LOWER(?) OR LOWER(description) LIKE LOWER(?) OR LOWER(brand) LIKE LOWER(?) "
            "OR LOWER(category) LIKE LOWER(?) OR LOWER(COALESCE(color,'')) LIKE LOWER(?) "
            "OR LOWER(COALESCE(material,'')) LIKE LOWER(?) OR LOWER(id) LIKE LOWER(?))"
        )
        params.extend([like_q] * 7)

    if category:
        clauses.append("LOWER(category) = LOWER(?)")
        params.append(category)
    if min_price is not None:
        clauses.append("price_inr >= ?")
        params.append(min_price)
    if max_price is not None:
        clauses.append("price_inr <= ?")
        params.append(max_price)
    if in_stock is True:
        clauses.append("in_stock = 1")
    elif in_stock is False:
        clauses.append("in_stock = 0")
    if color:
        clauses.append("LOWER(COALESCE(color,'')) = LOWER(?)")
        params.append(color)
    if material:
        clauses.append("LOWER(COALESCE(material,'')) LIKE LOWER(?)")
        params.append(f"%{material}%")
    if brand:
        clauses.append("LOWER(brand) = LOWER(?)")
        params.append(brand)
    if min_rating is not None:
        clauses.append("rating IS NOT NULL AND rating >= ?")
        params.append(min_rating)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_map = {
        "featured": "in_stock DESC, COALESCE(rating, 0) DESC, rating_count DESC",
        "price_asc": "price_inr ASC",
        "price_desc": "price_inr DESC",
        "rating_desc": "COALESCE(rating, 0) DESC, rating_count DESC",
        "title_asc": "title ASC",
    }
    order_sql = order_map.get(sort, order_map["featured"])

    with get_connection(pipeline.retriever.db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM products {where_sql} ORDER BY {order_sql}",
            params,
        ).fetchall()

        all_cats = conn.execute(
            "SELECT category, COUNT(*) as count FROM products GROUP BY category ORDER BY category ASC"
        ).fetchall()
        all_colors = conn.execute(
            "SELECT DISTINCT color FROM products WHERE color IS NOT NULL AND color != '' ORDER BY color ASC"
        ).fetchall()
        all_materials = conn.execute(
            "SELECT DISTINCT material FROM products WHERE material IS NOT NULL AND material != '' ORDER BY material ASC"
        ).fetchall()
        all_brands = conn.execute(
            "SELECT DISTINCT brand FROM products WHERE brand IS NOT NULL AND brand != '' ORDER BY brand ASC"
        ).fetchall()
        price_bounds = conn.execute(
            "SELECT MIN(price_inr) as min_p, MAX(price_inr) as max_p FROM products"
        ).fetchone()

    items = [row_to_product_dict(r) for r in rows]
    if size:
        target = size.strip().lower().replace(" ", "")
        items = [
            it for it in items
            if any(s.lower().replace(" ", "") == target for s in it.get("size_options", []))
        ]

    total = len(items)
    start = (page - 1) * page_size
    paged = items[start : start + page_size]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": paged,
        "facets": {
            "categories": [{"name": r["category"], "count": r["count"]} for r in all_cats],
            "colors": [r["color"] for r in all_colors],
            "materials": [r["material"] for r in all_materials],
            "brands": [r["brand"] for r in all_brands],
            "min_price_inr": float(price_bounds["min_p"] or 0),
            "max_price_inr": float(price_bounds["max_p"] or 0),
        },
    }


@router.get("/products/{product_id}")
def get_product_detail(product_id: str) -> Dict[str, Any]:
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found in catalogue.")
        product = row_to_product_dict(row)
        pol_rows = conn.execute("SELECT * FROM policy_sections ORDER BY section_id ASC").fetchall()

    applicable_policies: List[Dict[str, Any]] = []
    for pr in pol_rows:
        applies_to = json.loads(pr["applies_to_json"] or "[]")
        if "All" in applies_to or product["category"] in applies_to:
            applicable_policies.append(
                {
                    "section_id": pr["section_id"],
                    "policy_name": pr["policy_name"],
                    "title": pr["title"],
                    "content": pr["content"],
                    "applies_to": applies_to,
                    "source_file": pr["source_file"],
                    "is_demonstration": bool(pr["is_demonstration"]),
                }
            )

    return {"product": product, "applicable_policies": applicable_policies}


@router.get("/policies")
def list_policies() -> Dict[str, Any]:
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        rows = conn.execute("SELECT * FROM policy_sections ORDER BY section_id ASC").fetchall()
        meta = dict(
            (r["key"], r["value"])
            for r in conn.execute("SELECT key, value FROM dataset_metadata").fetchall()
        )
    sections = [
        PolicySectionRecord(
            section_id=r["section_id"],
            policy_name=r["policy_name"],
            title=r["title"],
            content=r["content"],
            applies_to=json.loads(r["applies_to_json"] or "[]"),
            source_file=r["source_file"],
            is_demonstration=bool(r["is_demonstration"]),
        ).model_dump()
        for r in rows
    ]
    return {
        "policy_label": meta.get("policy_label", "DEMONSTRATION_POLICY"),
        "is_demonstration": meta.get("is_demonstration_policy", "true") == "true",
        "sections": sections,
    }


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(request: ChatRequest) -> ChatResponse:
    pipeline = get_pipeline()
    return pipeline.handle_chat(request)


@router.get("/conversations")
def list_conversations() -> Dict[str, Any]:
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.title, c.constraints_json, c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c
            ORDER BY c.updated_at DESC
            LIMIT 40
            """
        ).fetchall()
    return {
        "conversations": [
            {
                "id": r["id"],
                "title": r["title"],
                "constraints": json.loads(r["constraints_json"] or "{}"),
                "message_count": int(r["message_count"]),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> Dict[str, Any]:
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        conv = conn.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        msgs = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY rowid ASC",
            (conversation_id,),
        ).fetchall()

    formatted_msgs = []
    for m in msgs:
        payload = json.loads(m["payload_json"]) if m["payload_json"] else None
        formatted_msgs.append(
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"],
                "response_type": m["response_type"],
                "payload": payload,
                "created_at": m["created_at"],
            }
        )

    return {
        "id": conv["id"],
        "title": conv["title"],
        "constraints": json.loads(conv["constraints_json"] or "{}"),
        "messages": formatted_msgs,
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str) -> Dict[str, Any]:
    pipeline = get_pipeline()
    with get_connection(pipeline.retriever.db_path) as conn:
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"status": "deleted", "conversation_id": conversation_id}


@router.get("/evaluation/cases")
def get_evaluation_cases() -> Dict[str, Any]:
    suite = load_test_cases()
    return suite


@router.get("/evaluation/latest")
def get_latest_evaluation() -> Dict[str, Any]:
    pipeline = get_pipeline()
    latest = get_latest_eval_run(db_path=pipeline.retriever.db_path)
    if not latest:
        return {
            "has_run": False,
            "status": "Not evaluated",
            "message": "No evaluation suite has been executed yet. Run the test suite to measure groundedness, refusal, clarification, latency, and token metrics.",
        }
    return {"has_run": True, **latest}


@router.post("/evaluation/run")
def trigger_evaluation_run(suite_path: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    pipeline = get_pipeline()
    resolved = Path(suite_path) if suite_path else None
    result = run_evaluation_suite(pipeline=pipeline, suite_path=resolved)
    return {"has_run": True, **result}
