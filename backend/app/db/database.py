from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from backend.app.core.config import get_settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_path(db_path: Optional[Path] = None) -> Path:
    if db_path is not None:
        return db_path
    return get_settings().resolve_path(get_settings().sqlite_db_path)


@contextmanager
def get_connection(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Create SQLite schema tables, indexes, and FTS5 table if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS dataset_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS products (
                rowid_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                id TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                subcategory TEXT,
                brand TEXT NOT NULL,
                price_inr REAL NOT NULL,
                currency TEXT NOT NULL DEFAULT 'INR',
                stock_qty INTEGER NOT NULL,
                in_stock INTEGER NOT NULL,
                rating REAL,
                rating_count INTEGER NOT NULL DEFAULT 0,
                color TEXT,
                material TEXT,
                size_options_json TEXT NOT NULL DEFAULT '[]',
                attributes_json TEXT NOT NULL DEFAULT '{}',
                image_url TEXT,
                dataset_source TEXT NOT NULL,
                is_synthetic INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_products_category ON products(category);
            CREATE INDEX IF NOT EXISTS idx_products_price ON products(price_inr);
            CREATE INDEX IF NOT EXISTS idx_products_in_stock ON products(in_stock);
            CREATE INDEX IF NOT EXISTS idx_products_brand ON products(brand);
            CREATE INDEX IF NOT EXISTS idx_products_color ON products(color);
            CREATE INDEX IF NOT EXISTS idx_products_material ON products(material);
            CREATE INDEX IF NOT EXISTS idx_products_rating ON products(rating);

            CREATE VIRTUAL TABLE IF NOT EXISTS products_fts USING fts5(
                id,
                title,
                description,
                category,
                subcategory,
                brand,
                color,
                material,
                attributes_text
            );

            CREATE TABLE IF NOT EXISTS policy_sections (
                section_id TEXT PRIMARY KEY,
                policy_name TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                applies_to_json TEXT NOT NULL DEFAULT '[]',
                source_file TEXT NOT NULL,
                is_demonstration INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                constraints_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                response_type TEXT,
                payload_json TEXT,
                latency_ms REAL,
                input_tokens INTEGER,
                output_tokens INTEGER,
                estimated_cost_usd REAL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);

            CREATE TABLE IF NOT EXISTS eval_runs (
                run_id TEXT PRIMARY KEY,
                dataset_label TEXT NOT NULL,
                model_name TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                metrics_json TEXT NOT NULL,
                results_json TEXT NOT NULL
            );
            """
        )


def row_to_product_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "category": row["category"],
        "subcategory": row["subcategory"],
        "brand": row["brand"],
        "price_inr": float(row["price_inr"]),
        "currency": row["currency"],
        "stock_qty": int(row["stock_qty"]),
        "in_stock": bool(row["in_stock"]),
        "rating": float(row["rating"]) if row["rating"] is not None else None,
        "rating_count": int(row["rating_count"]),
        "color": row["color"],
        "material": row["material"],
        "size_options": json.loads(row["size_options_json"] or "[]"),
        "attributes": json.loads(row["attributes_json"] or "{}"),
        "image_url": row["image_url"],
        "dataset_source": row["dataset_source"],
        "is_synthetic": bool(row["is_synthetic"]),
    }
