"""RapidFuzz and character 3-gram retrieval over product identity fields."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from app.database.connection import sqlite_session
from app.retrieval.normalizer import NormalizedQuery, compact_alnum, decompose_camelcase


@dataclass(frozen=True)
class FuzzyHit:
    """Ranked fuzzy or character n-gram similarity candidate (scores are uncalibrated [0..100])."""

    product_id: str
    score: float
    matched_fields: list[str]


@dataclass(frozen=True)
class _ProductIdentityRecord:
    product_id: str
    title_norm: str
    brand_low: str
    line_decomp_low: str
    line_compact: str
    identity_text: str
    identity_compact: str


def _char_trigrams(text: str) -> Counter[str]:
    cleaned = compact_alnum(text)
    if not cleaned:
        return Counter()
    padded = f"$${cleaned}$"
    return Counter(padded[i : i + 3] for i in range(len(padded) - 2))


class FuzzyAndNgramSearchEngine:
    """In-memory RapidFuzz and IDF-weighted character 3-gram searcher over 5,000 product identities."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._records: dict[str, _ProductIdentityRecord] = {}
        self._trigram_postings: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self._trigram_idf: dict[str, float] = {}
        self._doc_trigram_norms: dict[str, float] = {}
        self._loaded = False

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT product_id, title, brand, product_line, sub_category FROM products ORDER BY product_id ASC"
            ).fetchall()

        df: Counter[str] = Counter()
        raw_grams: dict[str, Counter[str]] = {}

        for r in rows:
            pid = r["product_id"]
            title_decomp = decompose_camelcase(r["title"]).lower()
            brand_low = r["brand"].lower()
            line_raw = r["product_line"] or ""
            line_decomp = decompose_camelcase(line_raw).lower()
            line_comp = compact_alnum(line_raw)
            sub_low = r["sub_category"].lower()

            # Exclude marketing description so fuzzy/n-gram matching targets product identity only
            id_text = f"{brand_low} {line_decomp} {title_decomp} {sub_low}".strip()
            id_comp = compact_alnum(f"{brand_low} {line_raw} {r['sub_category']}")

            self._records[pid] = _ProductIdentityRecord(
                product_id=pid,
                title_norm=title_decomp,
                brand_low=brand_low,
                line_decomp_low=line_decomp,
                line_compact=line_comp,
                identity_text=id_text,
                identity_compact=id_comp,
            )

            # Character 3-grams over brand + product line + title (captures joined/split/transposed spellings)
            grams = _char_trigrams(f"{r['brand']} {line_raw} {r['title']}")
            raw_grams[pid] = grams
            for g in grams:
                df[g] += 1

        n_docs = max(len(rows), 1)
        self._trigram_idf = {
            g: math.log(1.0 + (n_docs / (cnt + 0.5))) for g, cnt in df.items()
        }
        for pid, grams in raw_grams.items():
            sq_sum = 0.0
            for g, tf in grams.items():
                w = tf * self._trigram_idf[g]
                sq_sum += w * w
                self._trigram_postings[g].append((pid, tf))
            self._doc_trigram_norms[pid] = math.sqrt(sq_sum) if sq_sum > 0.0 else 1.0

        self._loaded = True

    def search_rapidfuzz(
        self,
        normalized: NormalizedQuery,
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
        min_score: float = 48.0,
    ) -> list[FuzzyHit]:
        """Rank products using RapidFuzz token_set_ratio + compact brand/line bonus."""
        self.ensure_loaded()
        if eligible_ids is not None and len(eligible_ids) == 0:
            return []

        q_content = " ".join(normalized.content_tokens).strip()
        q_comp = compact_alnum(q_content)
        if len(q_comp) < 3:
            return []

        target_ids = eligible_ids if eligible_ids is not None else self._records.keys()
        scored: list[tuple[float, str, list[str]]] = []

        for pid in target_ids:
            rec = self._records.get(pid)
            if rec is None:
                continue

            title_sim = float(fuzz.token_set_ratio(q_content, rec.title_norm))
            line_bonus = 0.0
            fields: list[str] = []

            if rec.line_compact and len(rec.line_compact) >= 4:
                if rec.line_compact in q_comp:
                    line_bonus += 18.0
                    fields.append("product_line")
                else:
                    l_sim = float(fuzz.partial_ratio(rec.line_compact, q_comp))
                    if l_sim >= 85.0:
                        line_bonus += (l_sim - 75.0) * 0.6
                        fields.append("product_line")

            if rec.brand_low in q_content or rec.brand_low in q_comp:
                line_bonus += 8.0
                fields.append("brand")

            combined = min(100.0, title_sim * 0.82 + line_bonus)
            if combined >= min_score:
                if "title" not in fields:
                    fields.append("title")
                scored.append((combined, pid, fields))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return [
            FuzzyHit(product_id=pid, score=round(sc, 3), matched_fields=flds)
            for sc, pid, flds in scored[:limit]
        ]

    def search_char_ngrams(
        self,
        normalized: NormalizedQuery,
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
        min_score: float = 15.0,
    ) -> list[FuzzyHit]:
        """Rank products via IDF-weighted character 3-gram cosine similarity (0..100 scale)."""
        self.ensure_loaded()
        if eligible_ids is not None and len(eligible_ids) == 0:
            return []

        q_content = " ".join(normalized.content_tokens).strip()
        q_grams = _char_trigrams(q_content)
        if not q_grams:
            return []

        q_sq = 0.0
        dot_acc: dict[str, float] = defaultdict(float)
        for g, q_tf in q_grams.items():
            idf = self._trigram_idf.get(g)
            if idf is None:
                continue
            qw = q_tf * idf
            q_sq += qw * qw
            for pid, d_tf in self._trigram_postings[g]:
                if eligible_ids is not None and pid not in eligible_ids:
                    continue
                dot_acc[pid] += qw * (d_tf * idf)

        if q_sq <= 0.0 or not dot_acc:
            return []
        q_norm = math.sqrt(q_sq)

        scored: list[tuple[float, str]] = []
        for pid, dot_val in dot_acc.items():
            cos_100 = (dot_val / (q_norm * self._doc_trigram_norms[pid])) * 100.0
            if cos_100 >= min_score:
                scored.append((cos_100, pid))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return [
            FuzzyHit(product_id=pid, score=round(sc, 3), matched_fields=["char_3gram_identity"])
            for sc, pid in scored[:limit]
        ]
