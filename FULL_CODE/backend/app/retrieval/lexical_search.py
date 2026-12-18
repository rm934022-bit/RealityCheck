"""SQLite FTS5 BM25 lexical indexer and searcher with explicit Python BM25 fallback."""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.database.connection import open_sqlite_connection, sqlite_session
from app.retrieval.document_builder import (
    compute_sqlite_catalogue_fingerprint,
    compute_sqlite_policy_fingerprint,
)
from app.retrieval.normalizer import NormalizedQuery, compact_alnum, decompose_camelcase

# FTS5 column weights: identity columns weighted strongly; marketing description weighted low (1.2)
PRODUCT_FTS5_WEIGHTS: tuple[float, ...] = (
    20.0,  # product_id
    10.0,  # title
    9.0,   # brand
    10.5,  # product_line
    8.5,   # sub_category
    4.0,   # category
    9.0,   # normalized_aliases
    6.0,   # attributes_text
    1.2,   # description
)

POLICY_FTS5_WEIGHTS: tuple[float, ...] = (
    14.0,  # section_id
    9.5,   # title
    8.5,   # topic_aliases
    3.0,   # body_text
)

_SAFE_FTS_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.IGNORECASE)
_FTS5_RESERVED_WORDS: frozenset[str] = frozenset({"and", "or", "not", "near"})


def check_sqlite_fts5_support() -> bool:
    """Verify whether the current Python sqlite3 runtime supports FTS5 + bm25()."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(content);")
        conn.execute("INSERT INTO _fts5_probe(content) VALUES ('probe');")
        conn.execute("SELECT bm25(_fts5_probe) FROM _fts5_probe WHERE _fts5_probe MATCH '\"probe\"';").fetchall()
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()


def sanitize_fts5_tokens(tokens: list[str]) -> list[str]:
    """Sanitize arbitrary user tokens into safe FTS5 literal terms with zero operator injection."""
    clean: list[str] = []
    for tok in tokens:
        for m in _SAFE_FTS_TOKEN_RE.finditer(tok.lower()):
            term = m.group(0)
            if term and term not in _FTS5_RESERVED_WORDS:
                if term not in clean:
                    clean.append(term)
            elif term in _FTS5_RESERVED_WORDS:
                # Even reserved words are safe when double-quoted, but skip boolean noise unless negated 'not'
                if term == "not" and term not in clean:
                    clean.append(term)
    return clean


def build_fts5_match_expression(tokens: list[str], *, operator: str = "OR") -> str:
    """Wrap sanitized tokens in double quotes so hyphens and reserved words never trigger syntax errors."""
    safe = sanitize_fts5_tokens(tokens)
    if not safe:
        return ""
    joiner = f" {operator} "
    return joiner.join(f'"{t.replace(chr(34), "")}"' for t in safe)


def _format_attributes_for_lexical_index(attrs: dict) -> str:
    parts: list[str] = []
    for k, v in sorted(attrs.items()):
        k_words = k.replace("_", " ")
        if isinstance(v, bool):
            if v:
                parts.append(f"{k} {k_words} yes true")
            else:
                parts.append(f"{k} {k_words} no false")
        elif isinstance(v, list):
            joined = " ".join(str(x) for x in v)
            parts.append(f"{k} {k_words} {joined}")
        elif v is not None:
            parts.append(f"{k} {k_words} {v}")
            # Include unit-joined and unit-spaced forms (e.g. output_w=65 -> '65w 65 w')
            if "_" in k and isinstance(v, (int, float)):
                unit = k.rsplit("_", 1)[1]
                parts.append(f"{v}{unit} {v} {unit}")
    return " ".join(parts)


def _build_product_aliases_text(title: str, brand: str, product_line: str | None, sub_category: str) -> str:
    pieces = [
        decompose_camelcase(title),
        compact_alnum(brand),
        decompose_camelcase(brand),
        sub_category.lower(),
    ]
    if product_line:
        pieces.append(decompose_camelcase(product_line))
        pieces.append(compact_alnum(product_line))
    return " ".join(pieces).lower()


@dataclass(frozen=True)
class LexicalHit:
    """Ranked BM25 lexical search result (higher score = stronger lexical relevance)."""

    item_id: str
    bm25_score: float
    matched_fields: list[str]


class _PythonBM25Fallback:
    """Explicit in-memory BM25 fallback used ONLY if SQLite FTS5 is unavailable."""

    def __init__(self, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._doc_tokens: dict[str, Counter[str]] = {}
        self._doc_lens: dict[str, int] = {}
        df: Counter[str] = Counter()
        for doc_id, text in docs.items():
            toks = re.findall(r"[a-z0-9]+", text.lower())
            cnt = Counter(toks)
            self._doc_tokens[doc_id] = cnt
            self._doc_lens[doc_id] = len(toks)
            for t in cnt:
                df[t] += 1
        n = max(len(docs), 1)
        self._avgdl = sum(self._doc_lens.values()) / n if docs else 1.0
        self._idf = {t: math.log(1.0 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(
        self,
        tokens: list[str],
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
    ) -> list[LexicalHit]:
        q_terms = sanitize_fts5_tokens(tokens)
        if not q_terms:
            return []
        scored: list[tuple[float, str]] = []
        target_ids = eligible_ids if eligible_ids is not None else self._doc_tokens.keys()
        for doc_id in target_ids:
            tf_map = self._doc_tokens.get(doc_id)
            if not tf_map:
                continue
            dl = self._doc_lens[doc_id]
            s = 0.0
            for qt in q_terms:
                tf = tf_map.get(qt, 0)
                if tf == 0:
                    continue
                idf = self._idf.get(qt, 0.0)
                denom = tf + self._k1 * (1.0 - self._b + self._b * (dl / self._avgdl))
                s += idf * (tf * (self._k1 + 1.0)) / denom
            if s > 0.0:
                scored.append((s, doc_id))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [LexicalHit(item_id=did, bm25_score=round(sc, 6), matched_fields=["bm25_fallback"]) for sc, did in scored[:limit]]


class LexicalSearchEngine:
    """Manages SQLite FTS5 product and policy BM25 indexes under storage/indexes/fts5_search.db."""

    def __init__(self, source_db_path: Path, indexes_dir: Path) -> None:
        self._source_db_path = source_db_path.resolve()
        self._indexes_dir = indexes_dir.resolve()
        self._fts_db_path = self._indexes_dir / "fts5_search.db"
        self.fts5_available: bool = check_sqlite_fts5_support()
        self._product_fallback: _PythonBM25Fallback | None = None
        self._policy_fallback: _PythonBM25Fallback | None = None

    @property
    def fts_db_path(self) -> Path:
        return self._fts_db_path

    def _source_checksums(self) -> tuple[str, str]:
        with sqlite_session(self._source_db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT meta_key, meta_value FROM dataset_metadata "
                "WHERE meta_key IN ('sha256_catalogue_csv', 'sha256_policy_md')"
            ).fetchall()
        m = {r["meta_key"]: r["meta_value"] for r in rows}
        return m.get("sha256_catalogue_csv", ""), m.get("sha256_policy_md", "")

    def _live_fingerprints(self) -> tuple[str, str]:
        return (
            compute_sqlite_catalogue_fingerprint(self._source_db_path),
            compute_sqlite_policy_fingerprint(self._source_db_path),
        )

    def is_index_current(self) -> bool:
        if not self.fts5_available or not self._fts_db_path.is_file():
            return False
        cat_sha, pol_sha = self._source_checksums()
        live_cat_fp, live_pol_fp = self._live_fingerprints()
        try:
            with sqlite_session(self._fts_db_path, readonly=True) as conn:
                rows = conn.execute("SELECT meta_key, meta_value FROM fts_metadata").fetchall()
                meta = {r["meta_key"]: r["meta_value"] for r in rows}
                p_cnt = int(conn.execute("SELECT COUNT(*) FROM products_fts").fetchone()[0])
                pol_cnt = int(conn.execute("SELECT COUNT(*) FROM policies_fts").fetchone()[0])
            return (
                meta.get("sha256_catalogue_csv") == cat_sha
                and meta.get("sha256_policy_md") == pol_sha
                and meta.get("sqlite_catalogue_sha256") == live_cat_fp
                and meta.get("sqlite_policy_sha256") == live_pol_fp
                and str(p_cnt) == meta.get("products_count")
                and str(pol_cnt) == meta.get("policies_count")
                and p_cnt > 0
                and pol_cnt > 0
            )
        except sqlite3.Error:
            return False

    def ensure_built(self, *, force_rebuild: bool = False, policy_topic_aliases: dict[str, str] | None = None) -> dict[str, int]:
        """Build or reuse the persistent FTS5 database atomically (or build fallback if FTS5 unavailable)."""
        if self.fts5_available and not force_rebuild and self.is_index_current():
            return self.stats()

        with sqlite_session(self._source_db_path, readonly=True) as src_conn:
            prod_rows = src_conn.execute(
                "SELECT product_id, title, brand, product_line, sub_category, category, "
                "attributes_json, description FROM products ORDER BY product_id ASC"
            ).fetchall()
            pol_rows = src_conn.execute(
                "SELECT section_id, title, body_text, is_parent FROM policy_sections ORDER BY display_order ASC"
            ).fetchall()
        cat_sha, pol_sha = self._source_checksums()
        live_cat_fp, live_pol_fp = self._live_fingerprints()

        if not self.fts5_available:
            p_docs = {
                r["product_id"]: f"{r['product_id']} {r['title']} {r['brand']} {r['product_line'] or ''} "
                f"{r['sub_category']} {_build_product_aliases_text(r['title'], r['brand'], r['product_line'], r['sub_category'])} "
                f"{_format_attributes_for_lexical_index(json.loads(r['attributes_json']))}"
                for r in prod_rows
            }
            pol_docs = {
                r["section_id"]: f"{r['section_id']} {r['title']} {(policy_topic_aliases or {}).get(r['section_id'], '')} {r['body_text']}"
                for r in pol_rows
            }
            self._product_fallback = _PythonBM25Fallback(p_docs)
            self._policy_fallback = _PythonBM25Fallback(pol_docs)
            return {"products_fts_count": len(p_docs), "policies_fts_count": len(pol_docs)}

        self._indexes_dir.mkdir(parents=True, exist_ok=True)
        staging = self._fts_db_path.with_name(f"fts5_search.db.staging.{os.getpid()}.tmp")
        if staging.exists():
            staging.unlink()

        conn = open_sqlite_connection(staging, readonly=False)
        try:
            conn.executescript(
                """
                CREATE TABLE fts_metadata (
                    meta_key TEXT PRIMARY KEY,
                    meta_value TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE products_fts USING fts5(
                    product_id UNINDEXED,
                    product_id_tok,
                    title,
                    brand,
                    product_line,
                    sub_category,
                    category,
                    normalized_aliases,
                    attributes_text,
                    description,
                    tokenize='unicode61 remove_diacritics 2'
                );
                CREATE VIRTUAL TABLE policies_fts USING fts5(
                    section_id UNINDEXED,
                    is_parent UNINDEXED,
                    section_id_tok,
                    title,
                    topic_aliases,
                    body_text,
                    tokenize='unicode61 remove_diacritics 2'
                );
                """
            )

            prod_payload = []
            for r in prod_rows:
                attrs = json.loads(r["attributes_json"])
                aliases = _build_product_aliases_text(
                    r["title"], r["brand"], r["product_line"], r["sub_category"]
                )
                attrs_txt = _format_attributes_for_lexical_index(attrs)
                prod_payload.append(
                    (
                        r["product_id"],
                        r["product_id"].lower(),
                        r["title"],
                        r["brand"],
                        r["product_line"] or "",
                        r["sub_category"],
                        r["category"],
                        aliases,
                        attrs_txt,
                        r["description"],
                    )
                )

            conn.executemany(
                "INSERT INTO products_fts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                prod_payload,
            )

            pol_payload = []
            alias_lookup = policy_topic_aliases or {}
            for pr in pol_rows:
                sid = pr["section_id"]
                pol_payload.append(
                    (
                        sid,
                        int(pr["is_parent"]),
                        sid,
                        pr["title"],
                        alias_lookup.get(sid, ""),
                        pr["body_text"],
                    )
                )
            conn.executemany(
                "INSERT INTO policies_fts VALUES (?, ?, ?, ?, ?, ?)",
                pol_payload,
            )

            conn.executemany(
                "INSERT INTO fts_metadata (meta_key, meta_value) VALUES (?, ?)",
                [
                    ("sha256_catalogue_csv", cat_sha),
                    ("sha256_policy_md", pol_sha),
                    ("sqlite_catalogue_sha256", live_cat_fp),
                    ("sqlite_policy_sha256", live_pol_fp),
                    ("products_count", str(len(prod_payload))),
                    ("policies_count", str(len(pol_payload))),
                ],
            )
            conn.commit()
        finally:
            conn.close()

        os.replace(staging, self._fts_db_path)
        return {"products_fts_count": len(prod_payload), "policies_fts_count": len(pol_payload)}

    def stats(self) -> dict[str, int]:
        if not self.fts5_available:
            return {
                "products_fts_count": len(self._product_fallback._doc_lens) if self._product_fallback else 0,
                "policies_fts_count": len(self._policy_fallback._doc_lens) if self._policy_fallback else 0,
            }
        if not self._fts_db_path.is_file():
            return {"products_fts_count": 0, "policies_fts_count": 0}
        with sqlite_session(self._fts_db_path, readonly=True) as conn:
            p_cnt = int(conn.execute("SELECT COUNT(*) FROM products_fts").fetchone()[0])
            pol_cnt = int(conn.execute("SELECT COUNT(*) FROM policies_fts").fetchone()[0])
        return {"products_fts_count": p_cnt, "policies_fts_count": pol_cnt}

    def search_products(
        self,
        normalized: NormalizedQuery,
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
    ) -> list[LexicalHit]:
        """Search products via weighted FTS5 BM25 (combining AND precision + OR recall safely)."""
        if eligible_ids is not None and len(eligible_ids) == 0:
            return []

        search_tokens = list(
            dict.fromkeys(normalized.content_tokens + normalized.decomposed_query.lower().split())
        )
        safe_tokens = sanitize_fts5_tokens(search_tokens)
        if not safe_tokens:
            return []

        if not self.fts5_available:
            if self._product_fallback is None:
                self.ensure_built()
            assert self._product_fallback is not None
            return self._product_fallback.search(safe_tokens, limit=limit, eligible_ids=eligible_ids)

        if not self._fts_db_path.is_file():
            self.ensure_built()

        w_sql = ", ".join(str(w) for w in PRODUCT_FTS5_WEIGHTS)
        # Note: SQLite bm25() returns negative numbers where more negative = better match; negate for positive score
        sql = (
            f"SELECT product_id, title, brand, product_line, sub_category, attributes_text, description, "
            f"(-1.0 * bm25(products_fts, 0.0, {w_sql})) AS score "
            f"FROM products_fts WHERE products_fts MATCH ? "
            f"ORDER BY score DESC, product_id ASC LIMIT ?"
        )

        # Fetch generous pool if filtering by eligible_ids
        fetch_cap = 5000 if eligible_ids is not None else max(limit * 3, 60)
        collected: dict[str, tuple[float, list[str]]] = {}

        with sqlite_session(self._fts_db_path, readonly=True) as conn:
            # Pass 1: Strict conjunctive AND match (boosted by 1.35x because all terms matched)
            if len(safe_tokens) > 1:
                and_expr = build_fts5_match_expression(safe_tokens, operator="AND")
                if and_expr:
                    for row in conn.execute(sql, (and_expr, fetch_cap)).fetchall():
                        pid = row["product_id"]
                        if eligible_ids is not None and pid not in eligible_ids:
                            continue
                        collected[pid] = (
                            float(row["score"]) * 1.35,
                            _identify_matched_columns(row, safe_tokens),
                        )

            # Pass 2: Disjunctive OR match to capture noisy/partial multi-word queries
            or_expr = build_fts5_match_expression(safe_tokens, operator="OR")
            if or_expr:
                for row in conn.execute(sql, (or_expr, fetch_cap)).fetchall():
                    pid = row["product_id"]
                    if eligible_ids is not None and pid not in eligible_ids:
                        continue
                    sc = float(row["score"])
                    if pid not in collected or sc > collected[pid][0]:
                        collected[pid] = (sc, _identify_matched_columns(row, safe_tokens))

        ranked = sorted(collected.items(), key=lambda kv: (-kv[1][0], kv[0]))[:limit]
        return [
            LexicalHit(item_id=pid, bm25_score=round(val[0], 6), matched_fields=val[1])
            for pid, val in ranked
        ]

    def has_conjunctive_product_match(
        self,
        tokens: list[str],
        *,
        eligible_ids: set[str] | None = None,
    ) -> bool:
        """Return True iff all sanitized subject tokens co-occur in at least one catalogue product."""
        safe_tokens = sanitize_fts5_tokens(tokens)
        if not safe_tokens:
            return False

        if not self.fts5_available:
            if self._product_fallback is None:
                self.ensure_built()
            assert self._product_fallback is not None
            hits = self._product_fallback.search(safe_tokens, limit=1, eligible_ids=eligible_ids)
            return any(all(tok in self._product_fallback._doc_tokens.get(h.item_id, ()) for tok in safe_tokens) for h in hits)

        if not self._fts_db_path.is_file():
            self.ensure_built()

        and_expr = build_fts5_match_expression(safe_tokens, operator="AND")
        if not and_expr:
            return False

        sql = "SELECT product_id FROM products_fts WHERE products_fts MATCH ? LIMIT ?"
        fetch_cap = 200 if eligible_ids is not None else 1
        with sqlite_session(self._fts_db_path, readonly=True) as conn:
            rows = conn.execute(sql, (and_expr, fetch_cap)).fetchall()
        if not rows:
            return False
        if eligible_ids is None:
            return True
        return any(r["product_id"] in eligible_ids for r in rows)

    def search_policies(
        self,
        normalized: NormalizedQuery,
        *,
        limit: int = 10,
        include_parent_sections: bool = False,
        extra_tokens: list[str] | None = None,
    ) -> list[LexicalHit]:
        """Search policy sections via weighted FTS5 BM25."""
        tokens = list(dict.fromkeys(normalized.content_tokens + (extra_tokens or [])))
        safe_tokens = sanitize_fts5_tokens(tokens)
        if not safe_tokens:
            return []

        if not self.fts5_available:
            if self._policy_fallback is None:
                self.ensure_built()
            assert self._policy_fallback is not None
            return self._policy_fallback.search(safe_tokens, limit=limit)

        if not self._fts_db_path.is_file():
            self.ensure_built()

        or_expr = build_fts5_match_expression(safe_tokens, operator="OR")
        if not or_expr:
            return []

        w_sql = ", ".join(str(w) for w in POLICY_FTS5_WEIGHTS)
        parent_clause = "" if include_parent_sections else "AND is_parent = 0"
        sql = (
            f"SELECT section_id, title, topic_aliases, body_text, "
            f"(-1.0 * bm25(policies_fts, 0.0, 0.0, {w_sql})) AS score "
            f"FROM policies_fts WHERE policies_fts MATCH ? {parent_clause} "
            f"ORDER BY score DESC, section_id ASC LIMIT ?"
        )
        with sqlite_session(self._fts_db_path, readonly=True) as conn:
            rows = conn.execute(sql, (or_expr, limit)).fetchall()

        hits: list[LexicalHit] = []
        for r in rows:
            mfields: list[str] = []
            t_low = r["title"].lower()
            b_low = r["body_text"].lower()
            a_low = r["topic_aliases"].lower()
            if any(tok in t_low for tok in safe_tokens):
                mfields.append("title")
            if any(tok in a_low for tok in safe_tokens):
                mfields.append("topic_aliases")
            if any(tok in b_low for tok in safe_tokens):
                mfields.append("body_text")
            hits.append(
                LexicalHit(
                    item_id=r["section_id"],
                    bm25_score=round(float(r["score"]), 6),
                    matched_fields=mfields or ["fts5"],
                )
            )
        return hits


def _identify_matched_columns(row: sqlite3.Row, safe_tokens: list[str]) -> list[str]:
    matched: list[str] = []
    for col in ("title", "brand", "product_line", "sub_category", "attributes_text", "description"):
        val = (row[col] or "").lower()
        if any(t in val for t in safe_tokens):
            matched.append("attributes" if col == "attributes_text" else col)
    return matched or ["fts5"]
