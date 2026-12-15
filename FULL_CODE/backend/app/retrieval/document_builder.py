"""Deterministic embedding document builder with content SHA-256 hashing."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from app.database.connection import sqlite_session
from app.retrieval.normalizer import decompose_camelcase

DOCUMENT_BUILDER_VERSION: str = "2.0.0"


@dataclass(frozen=True)
class EmbeddingDocument:
    """Deterministic text passage prepared for embedding generation."""

    item_id: str
    text: str
    content_sha256: str


def _sha256_str(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compute_corpus_sha256(docs: list[EmbeddingDocument]) -> str:
    """Compute a single order-preserving SHA-256 over all (item_id, content_sha256) pairs."""
    hasher = hashlib.sha256()
    for doc in docs:
        hasher.update(f"{doc.item_id}:{doc.content_sha256}\n".encode("utf-8"))
    return hasher.hexdigest()


def compute_sqlite_catalogue_fingerprint(db_path: Path) -> str:
    """Deterministic fingerprint over all product IDs, prices, stock, attributes, and descriptions."""
    hasher = hashlib.sha256()
    with sqlite_session(db_path, readonly=True) as conn:
        rows = conn.execute(
            "SELECT product_id, title, brand, product_line, category, sub_category, "
            "price_inr, mrp_inr, stock_status, rating, review_count, attributes_json, description "
            "FROM products ORDER BY product_id ASC"
        ).fetchall()
    for r in rows:
        hasher.update(
            json.dumps(
                [
                    r["product_id"],
                    r["title"],
                    r["brand"],
                    r["product_line"] or "",
                    r["category"],
                    r["sub_category"],
                    int(r["price_inr"]),
                    int(r["mrp_inr"]),
                    r["stock_status"],
                    float(r["rating"]) if r["rating"] is not None else None,
                    int(r["review_count"]) if r["review_count"] is not None else None,
                    r["attributes_json"],
                    r["description"],
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        hasher.update(b"\n")
    return hasher.hexdigest()


def compute_sqlite_policy_fingerprint(db_path: Path) -> str:
    """Deterministic fingerprint over all policy sections and subsection bodies."""
    hasher = hashlib.sha256()
    with sqlite_session(db_path, readonly=True) as conn:
        rows = conn.execute(
            "SELECT section_id, parent_section_id, is_parent, title, body_text "
            "FROM policy_sections ORDER BY display_order ASC, section_id ASC"
        ).fetchall()
    for r in rows:
        hasher.update(
            json.dumps(
                [
                    r["section_id"],
                    r["parent_section_id"] or "",
                    int(r["is_parent"]),
                    r["title"],
                    r["body_text"],
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        hasher.update(b"\n")
    return hasher.hexdigest()


class DocumentBuilder:
    """Generates deterministic product and policy passages strictly from authoritative facts."""

    def build_product_documents(self, db_path: Path) -> list[EmbeddingDocument]:
        with sqlite_session(db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT product_id, title, brand, product_line, category, sub_category, "
                "attributes_json, description FROM products ORDER BY product_id ASC"
            ).fetchall()

        docs: list[EmbeddingDocument] = []
        for r in rows:
            pid = r["product_id"]
            attrs = json.loads(r["attributes_json"])
            attr_parts: list[str] = []
            for k in sorted(attrs.keys()):
                v = attrs[k]
                if v is None:
                    continue
                label = k.replace("_", " ")
                if isinstance(v, bool):
                    attr_parts.append(f"{label}: {'yes' if v else 'no'}")
                elif isinstance(v, list):
                    if v:
                        attr_parts.append(f"{label}: {', '.join(str(x) for x in v)}")
                else:
                    attr_parts.append(f"{label}: {v}")

            line_text = ""
            if r["product_line"]:
                decomp_line = decompose_camelcase(r["product_line"])
                line_text = (
                    f"Product Line: {r['product_line']} ({decomp_line}). "
                    if decomp_line != r["product_line"]
                    else f"Product Line: {r['product_line']}. "
                )

            attrs_sentence = f"Specifications: {'; '.join(attr_parts)}. " if attr_parts else ""
            passage = (
                f"{r['title']}. "
                f"Brand: {r['brand']}. "
                f"{line_text}"
                f"Category: {r['category']} > {r['sub_category']}. "
                f"{attrs_sentence}"
                f"Details: {r['description']}"
            )
            docs.append(
                EmbeddingDocument(
                    item_id=pid,
                    text=passage,
                    content_sha256=_sha256_str(passage),
                )
            )
        return docs

    def build_policy_documents(self, db_path: Path) -> list[EmbeddingDocument]:
        with sqlite_session(db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT section_id, parent_section_id, is_parent, title, body_text "
                "FROM policy_sections ORDER BY display_order ASC"
            ).fetchall()

        parent_titles = {r["section_id"]: r["title"] for r in rows if r["is_parent"]}
        docs: list[EmbeddingDocument] = []
        for r in rows:
            if r["is_parent"]:
                continue
            sid = r["section_id"]
            p_title = parent_titles.get(r["parent_section_id"], "")
            passage = (
                f"Policy Section {sid} — {p_title}: {r['title']}. "
                f"{r['body_text']}"
            )
            docs.append(
                EmbeddingDocument(
                    item_id=sid,
                    text=passage,
                    content_sha256=_sha256_str(passage),
                )
            )
        return docs
