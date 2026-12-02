from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    import faiss  # type: ignore
except ImportError:
    faiss = None

from backend.app.core.config import get_settings
from backend.app.db.database import get_connection, row_to_product_dict
from backend.app.db.schemas import ConstraintState, PolicySectionRecord, ProductRecord
from backend.app.nlu.parser import ParsedQuery
from backend.app.retrieval.build_index import build_faiss_indexes
from backend.app.retrieval.embeddings import BaseEmbedder, get_embedder


ABSENT_ITEM_TERMS: Tuple[str, ...] = (
    "iphone",
    "macbook",
    "ipad",
    "airpods",
    "apple",
    "samsung",
    "smartphone",
    "mobile phone",
    "cellphone",
    "playstation",
    "ps5",
    "xbox",
    "nintendo",
    "rolex",
    "television",
    "tv",
    "refrigerator",
    "fridge",
    "washing machine",
    "air conditioner",
    "microwave oven",
    "sofa",
    "mattress",
    "dslr",
    "perfume",
    "bicycle",
)


@dataclass
class RetrievalResult:
    products: List[ProductRecord] = field(default_factory=list)
    product_scores: Dict[str, float] = field(default_factory=dict)
    matched_fields_by_id: Dict[str, List[str]] = field(default_factory=dict)
    policies: List[PolicySectionRecord] = field(default_factory=list)
    diagnostic_note: Optional[str] = None
    out_of_catalogue_term: Optional[str] = None
    total_sql_candidates: int = 0


class HybridRetriever:
    """Combines SQLite hard constraint filtering with FAISS (or NumPy fallback) semantic ranking."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        product_index_path: Optional[Path] = None,
        product_id_map_path: Optional[Path] = None,
        policy_index_path: Optional[Path] = None,
        policy_id_map_path: Optional[Path] = None,
        embedder: Optional[BaseEmbedder] = None,
    ) -> None:
        settings = get_settings()
        self.db_path = db_path or settings.resolve_path(settings.sqlite_db_path)
        self.product_index_path = product_index_path or settings.resolve_path(settings.faiss_index_path)
        self.product_id_map_path = product_id_map_path or settings.resolve_path(settings.faiss_id_map_path)
        self.policy_index_path = policy_index_path or settings.resolve_path(settings.policy_faiss_index_path)
        self.policy_id_map_path = policy_id_map_path or settings.resolve_path(settings.policy_faiss_id_map_path)
        self.embedder = embedder or get_embedder()

        self._product_index: Any = None
        self._product_matrix: Optional[np.ndarray] = None
        self._product_ids: List[str] = []
        self._product_id_to_pos: Dict[str, int] = {}

        self._policy_index: Any = None
        self._policy_matrix: Optional[np.ndarray] = None
        self._policy_ids: List[str] = []
        self._policy_id_to_pos: Dict[str, int] = {}

    def ensure_indexes_loaded(self) -> None:
        prod_npy = self.product_index_path.with_suffix(".npy")
        pol_npy = self.policy_index_path.with_suffix(".npy")

        has_prod_vecs = self.product_index_path.exists() if faiss is not None else prod_npy.exists()
        has_pol_vecs = self.policy_index_path.exists() if faiss is not None else pol_npy.exists()

        need_build = not (
            has_prod_vecs
            and has_pol_vecs
            and self.product_id_map_path.exists()
            and self.policy_id_map_path.exists()
        )
        if need_build:
            build_faiss_indexes(
                db_path=self.db_path,
                product_index_path=self.product_index_path,
                product_id_map_path=self.product_id_map_path,
                policy_index_path=self.policy_index_path,
                policy_id_map_path=self.policy_id_map_path,
                embedder=self.embedder,
            )

        if self._product_ids == []:
            prod_meta = json.loads(self.product_id_map_path.read_text(encoding="utf-8"))
            self._product_ids = prod_meta["ids"]
            self._product_id_to_pos = {pid: idx for idx, pid in enumerate(self._product_ids)}

        if self._product_index is None and faiss is not None and self.product_index_path.exists():
            self._product_index = faiss.read_index(str(self.product_index_path))
        if self._product_matrix is None and prod_npy.exists():
            self._product_matrix = np.load(str(prod_npy))

        if self._policy_ids == []:
            pol_meta = json.loads(self.policy_id_map_path.read_text(encoding="utf-8"))
            self._policy_ids = pol_meta["ids"]
            self._policy_id_to_pos = {sid: idx for idx, sid in enumerate(self._policy_ids)}

        if self._policy_index is None and faiss is not None and self.policy_index_path.exists():
            self._policy_index = faiss.read_index(str(self.policy_index_path))
        if self._policy_matrix is None and pol_npy.exists():
            self._policy_matrix = np.load(str(pol_npy))

    def reload_indexes(self) -> None:
        self._product_index = None
        self._product_matrix = None
        self._product_ids = []
        self._policy_index = None
        self._policy_matrix = None
        self._policy_ids = []
        self.ensure_indexes_loaded()

    def get_known_brands(self) -> List[str]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT DISTINCT brand FROM products ORDER BY brand ASC").fetchall()
        return [str(r["brand"]) for r in rows if r["brand"]]

    def _query_sql_candidates(self, constraints: ConstraintState) -> List[ProductRecord]:
        clauses: List[str] = []
        params: List[Any] = []

        if constraints.category:
            clauses.append("LOWER(category) = LOWER(?)")
            params.append(constraints.category)

        if constraints.subcategory:
            sub = constraints.subcategory.lower().rstrip("s")
            clauses.append(
                "(LOWER(COALESCE(subcategory, '')) = LOWER(?) OR LOWER(COALESCE(subcategory, '')) LIKE LOWER(?) OR LOWER(title) LIKE LOWER(?))"
            )
            params.extend([constraints.subcategory, f"%{sub}%", f"%{sub}%"])

        if constraints.max_price_inr is not None:
            clauses.append("price_inr <= ?")
            params.append(constraints.max_price_inr)

        if constraints.min_price_inr is not None:
            clauses.append("price_inr >= ?")
            params.append(constraints.min_price_inr)

        if constraints.color:
            clauses.append("LOWER(COALESCE(color, '')) = LOWER(?)")
            params.append(constraints.color)

        if constraints.material:
            clauses.append("LOWER(COALESCE(material, '')) LIKE LOWER(?)")
            params.append(f"%{constraints.material}%")

        if constraints.brand:
            clauses.append("LOWER(brand) = LOWER(?)")
            params.append(constraints.brand)

        if constraints.in_stock_only is True:
            clauses.append("in_stock = 1")

        if constraints.min_rating is not None:
            clauses.append("rating IS NOT NULL AND rating >= ?")
            params.append(constraints.min_rating)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM products {where_sql} ORDER BY rowid_seq ASC"

        with get_connection(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()

        products = [ProductRecord(**row_to_product_dict(r)) for r in rows]

        if constraints.size:
            target_size = constraints.size.lower().replace(" ", "")
            filtered: List[ProductRecord] = []
            for p in products:
                opts = {s.lower().replace(" ", "") for s in p.size_options}
                if target_size in opts:
                    filtered.append(p)
            products = filtered

        if constraints.subcategory and constraints.subcategory.lower() == "shirts":
            products = [
                p
                for p in products
                if (p.subcategory or "").lower() in {"shirts", "shirt", "jackets"}
                or ("shirt" in p.title.lower() and "t-shirt" not in p.title.lower())
            ]

        return products

    def _detect_absent_item_term(self, parsed: ParsedQuery) -> Optional[str]:
        norm = parsed.normalized_query
        for term in ABSENT_ITEM_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", norm):
                with get_connection(self.db_path) as conn:
                    hit = conn.execute(
                        """
                        SELECT id FROM products
                        WHERE LOWER(title) LIKE ? OR LOWER(description) LIKE ?
                           OR LOWER(category) LIKE ? OR LOWER(brand) LIKE ?
                        LIMIT 1
                        """,
                        (f"%{term}%", f"%{term}%", f"%{term}%", f"%{term}%"),
                    ).fetchone()
                if not hit:
                    return term
        return None

    def _score_candidates_faiss(
        self,
        query_text: str,
        candidates: List[ProductRecord],
    ) -> Dict[str, float]:
        self.ensure_indexes_loaded()
        if not candidates:
            return {}

        q_vec = self.embedder.encode([query_text])
        pos_list = [
            self._product_id_to_pos[p.id]
            for p in candidates
            if p.id in self._product_id_to_pos
        ]
        if not pos_list:
            return {}

        if faiss is not None and self._product_index is not None and self._product_index.ntotal > 0:
            selector = faiss.IDSelectorBatch(pos_list)
            params = faiss.SearchParameters(sel=selector)
            distances, indices = self._product_index.search(q_vec, len(pos_list), params=params)
            scores: Dict[str, float] = {}
            for idx, dist in zip(indices[0], distances[0]):
                if 0 <= idx < len(self._product_ids):
                    scores[self._product_ids[idx]] = float(dist)
            return scores

        if self._product_matrix is not None and self._product_matrix.shape[0] > 0:
            sub_mat = self._product_matrix[pos_list]
            dots = sub_mat @ q_vec[0]
            return {
                self._product_ids[pos]: float(score)
                for pos, score in zip(pos_list, dots)
            }

        return {}

    def _lexical_overlap_score(self, keywords: List[str], product: ProductRecord) -> Tuple[float, List[str]]:
        if not keywords:
            return 0.0, []
        haystack = " ".join(
            [
                product.id,
                product.title,
                product.description,
                product.category,
                product.subcategory or "",
                product.brand,
                product.color or "",
                product.material or "",
                " ".join(f"{k} {v}" for k, v in product.attributes.items()),
            ]
        ).lower()
        hits = [kw for kw in keywords if kw.lower() in haystack]
        return len(hits) / max(len(keywords), 1), hits

    def _build_zero_match_diagnostic(self, constraints: ConstraintState) -> str:
        notes: List[str] = []
        if constraints.max_price_inr is not None:
            relaxed = constraints.model_copy(update={"max_price_inr": None})
            alt = self._query_sql_candidates(relaxed)
            if alt:
                min_p = min(p.price_inr for p in alt)
                notes.append(
                    f"No matching items found at or below ₹{constraints.max_price_inr:,.0f}; closest matching items start at ₹{min_p:,.0f}."
                )
        if not notes and constraints.color:
            relaxed = constraints.model_copy(update={"color": None})
            alt = self._query_sql_candidates(relaxed)
            if alt:
                avail_colors = sorted({p.color for p in alt if p.color})
                if avail_colors:
                    notes.append(
                        f"No items matched color '{constraints.color}'. Available verified colors for those criteria: {', '.join(avail_colors)}."
                    )
        if not notes and constraints.in_stock_only:
            relaxed = constraints.model_copy(update={"in_stock_only": None})
            alt = self._query_sql_candidates(relaxed)
            if alt:
                notes.append(
                    f"Found {len(alt)} matching catalogue SKU(s), but they are currently out of stock."
                )
        return " ".join(notes) if notes else "No catalogue products matched all requested constraints."

    def search_products(self, parsed: ParsedQuery, limit: int = 8) -> RetrievalResult:
        self.ensure_indexes_loaded()

        if parsed.explicit_product_ids:
            placeholders = ",".join("?" for _ in parsed.explicit_product_ids)
            with get_connection(self.db_path) as conn:
                rows = conn.execute(
                    f"SELECT * FROM products WHERE id IN ({placeholders})",
                    parsed.explicit_product_ids,
                ).fetchall()
            products = [ProductRecord(**row_to_product_dict(r)) for r in rows]
            matched_fields = {p.id: ["product_id"] for p in products}
            scores = {p.id: 1.0 for p in products}
            policies = self.search_policies(parsed.raw_query, [p.category for p in products], limit=3)
            return RetrievalResult(
                products=products,
                product_scores=scores,
                matched_fields_by_id=matched_fields,
                policies=policies,
                total_sql_candidates=len(products),
            )

        absent_term = self._detect_absent_item_term(parsed)
        if absent_term:
            policies = self.search_policies(parsed.raw_query, [], limit=2) if parsed.policy_query_active else []
            return RetrievalResult(
                products=[],
                policies=policies,
                out_of_catalogue_term=absent_term,
                diagnostic_note=f"No '{absent_term}' products exist in the verified catalogue.",
                total_sql_candidates=0,
            )

        if parsed.intent == "policy_query":
            policies = self.search_policies(parsed.raw_query, [], limit=4)
            return RetrievalResult(products=[], policies=policies, total_sql_candidates=0)

        constraints = parsed.merged_constraints
        candidates = self._query_sql_candidates(constraints)
        total_sql = len(candidates)

        if not candidates:
            diag = self._build_zero_match_diagnostic(constraints)
            policies = self.search_policies(parsed.raw_query, [], limit=2) if parsed.policy_query_active else []
            return RetrievalResult(
                products=[],
                policies=policies,
                diagnostic_note=diag,
                total_sql_candidates=0,
            )

        semantic_query = parsed.normalized_query or " ".join(constraints.keywords) or (constraints.category or "")
        faiss_scores = self._score_candidates_faiss(semantic_query, candidates)

        has_structured_filter = any(
            [
                constraints.category,
                constraints.subcategory,
                constraints.color,
                constraints.material,
                constraints.brand,
                constraints.max_price_inr is not None,
                constraints.min_price_inr is not None,
                constraints.size,
                constraints.min_rating is not None,
            ]
        )

        ranked: List[Tuple[float, ProductRecord, List[str]]] = []
        for p in candidates:
            sem = faiss_scores.get(p.id, 0.0)
            lex, kw_hits = self._lexical_overlap_score(constraints.keywords, p)
            matched_fields: List[str] = []
            if constraints.category:
                matched_fields.append(f"category:{p.category}")
            if constraints.color and p.color:
                matched_fields.append(f"color:{p.color}")
            if constraints.material and p.material:
                matched_fields.append(f"material:{p.material}")
            if constraints.max_price_inr is not None:
                matched_fields.append(f"price<=₹{constraints.max_price_inr:,.0f}")
            if kw_hits:
                matched_fields.extend(f"term:{kw}" for kw in kw_hits)

            if not has_structured_filter and constraints.keywords:
                if lex == 0.0 and sem < 0.34:
                    continue

            in_stock_bonus = 0.05 if p.in_stock else -0.15
            combined = sem + (0.35 * lex) + in_stock_bonus
            ranked.append((combined, p, matched_fields))

        if not ranked:
            return RetrievalResult(
                products=[],
                policies=[],
                diagnostic_note="No catalogue items sufficiently matched your search terms.",
                total_sql_candidates=total_sql,
            )

        if parsed.sort_preference == "price_asc":
            ranked.sort(key=lambda item: (not item[1].in_stock, item[1].price_inr, -item[0]))
        elif parsed.sort_preference == "rating_desc":
            ranked.sort(key=lambda item: (not item[1].in_stock, -(item[1].rating or 0.0), -item[0]))
        else:
            ranked.sort(key=lambda item: item[0], reverse=True)

        top = ranked[:limit]
        products = [item[1] for item in top]
        scores_out = {item[1].id: round(item[0], 4) for item in top}
        fields_out = {item[1].id: item[2] for item in top}
        cats = list({p.category for p in products})
        policies = self.search_policies(parsed.raw_query, cats, limit=3) if (parsed.policy_query_active or parsed.requested_specs) else []

        return RetrievalResult(
            products=products,
            product_scores=scores_out,
            matched_fields_by_id=fields_out,
            policies=policies,
            total_sql_candidates=total_sql,
        )

    def search_policies(
        self,
        query: str,
        product_categories: List[str],
        limit: int = 3,
    ) -> List[PolicySectionRecord]:
        self.ensure_indexes_loaded()
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM policy_sections ORDER BY section_id ASC").fetchall()
        if not rows:
            return []

        all_policies: Dict[str, PolicySectionRecord] = {}
        for r in rows:
            all_policies[r["section_id"]] = PolicySectionRecord(
                section_id=r["section_id"],
                policy_name=r["policy_name"],
                title=r["title"],
                content=r["content"],
                applies_to=json.loads(r["applies_to_json"] or "[]"),
                source_file=r["source_file"],
                is_demonstration=bool(r["is_demonstration"]),
            )

        q_lower = query.lower()
        q_vec = self.embedder.encode([query])
        scored: List[Tuple[float, PolicySectionRecord]] = []

        faiss_scores: Dict[str, float] = {}
        if faiss is not None and self._policy_index is not None and self._policy_index.ntotal > 0:
            dists, idxs = self._policy_index.search(q_vec, min(len(self._policy_ids), 10))
            for idx, dist in zip(idxs[0], dists[0]):
                if 0 <= idx < len(self._policy_ids):
                    faiss_scores[self._policy_ids[idx]] = float(dist)
        elif self._policy_matrix is not None and self._policy_matrix.shape[0] > 0:
            dots = self._policy_matrix @ q_vec[0]
            for sid, score in zip(self._policy_ids, dots):
                faiss_scores[sid] = float(score)

        for sid, pol in all_policies.items():
            score = faiss_scores.get(sid, 0.0)
            if any(w in q_lower for w in ("return", "exchange", "refund", "days")) and sid.startswith("POL-RET"):
                score += 0.35
            if any(w in q_lower for w in ("warranty", "guarantee", "defect")) and sid.startswith("POL-WAR"):
                score += 0.35
            if any(w in q_lower for w in ("ship", "shipping", "delivery", "express", "dispatch")) and sid.startswith("POL-SHP"):
                score += 0.35
            if any(w in q_lower for w in ("cancel", "price match", "gst")) and sid.startswith("POL-CAN"):
                score += 0.35
            if product_categories and any(cat in pol.applies_to for cat in product_categories):
                score += 0.12
            scored.append((score, pol))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]
