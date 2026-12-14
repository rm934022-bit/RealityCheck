"""Interpretable Weighted Reciprocal Rank Fusion (WRRF) with deterministic tie-breaking."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from app.retrieval.contracts import CandidateSignalBreakdown


@dataclass(frozen=True)
class FusionWeights:
    """Interpretable channel weights for Reciprocal Rank Fusion (score = sum(w_c / (k + rank_c)))."""

    rrf_k: int = 60
    exact_id: float = 10.0
    exact_title: float = 6.0
    entity_identity: float = 4.5
    fts5_bm25: float = 2.4
    rapidfuzz: float = 1.8
    char_ngram: float = 1.1
    semantic_faiss: float = 1.6


@dataclass
class FusedCandidateEntry:
    """Aggregated multi-channel fusion signals for a single item ID."""

    item_id: str
    rrf_score: float = 0.0
    match_methods: list[str] = field(default_factory=list)
    matching_fields: list[str] = field(default_factory=list)
    breakdown: CandidateSignalBreakdown = field(default_factory=CandidateSignalBreakdown)


class WeightedRankFuser:
    """Combines heterogeneous rank lists without assuming BM25, fuzzy, and cosine scores share a scale."""

    def __init__(self, weights: FusionWeights | None = None) -> None:
        self._w = weights or FusionWeights()

    def fuse(
        self,
        *,
        exact_id_hits: list[str] | None = None,
        exact_title_hits: list[str] | None = None,
        entity_hits: list[tuple[str, list[str]]] | None = None,
        fts5_hits: list[tuple[str, float, list[str]]] | None = None,
        fuzzy_hits: list[tuple[str, float, list[str]]] | None = None,
        ngram_hits: list[tuple[str, float, list[str]]] | None = None,
        semantic_hits: list[tuple[str, float]] | None = None,
        eligible_ids: set[str] | None = None,
    ) -> list[FusedCandidateEntry]:
        entries: dict[str, FusedCandidateEntry] = defaultdict(lambda: FusedCandidateEntry(item_id=""))

        def _get(iid: str) -> FusedCandidateEntry:
            ent = entries[iid]
            if not ent.item_id:
                ent.item_id = iid
            return ent

        def _allowed(iid: str) -> bool:
            return eligible_ids is None or iid in eligible_ids

        def _add_fields(ent: FusedCandidateEntry, flds: list[str]) -> None:
            for f in flds:
                if f not in ent.matching_fields:
                    ent.matching_fields.append(f)

        k = self._w.rrf_k

        for r_idx, iid in enumerate(exact_id_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.exact_id / (k + r_idx)
            ent.breakdown.exact_id_rank = r_idx
            ent.match_methods.append("exact_product_id")
            _add_fields(ent, ["product_id"])

        for r_idx, iid in enumerate(exact_title_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.exact_title / (k + r_idx)
            ent.breakdown.exact_title_rank = r_idx
            ent.match_methods.append("exact_title")
            _add_fields(ent, ["title"])

        for r_idx, (iid, flds) in enumerate(entity_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            # Note: All variants of the exact resolved (brand + product_line) share rank 1 priority when tied!
            ent.rrf_score += self._w.entity_identity / (k + 1)
            ent.breakdown.entity_rank = r_idx
            ent.match_methods.append("entity_brand_line")
            _add_fields(ent, flds)

        for r_idx, (iid, bm25_val, flds) in enumerate(fts5_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.fts5_bm25 / (k + r_idx)
            ent.breakdown.fts5_rank = r_idx
            ent.breakdown.fts5_bm25 = bm25_val
            ent.match_methods.append("fts5_bm25")
            _add_fields(ent, flds)

        for r_idx, (iid, fz_val, flds) in enumerate(fuzzy_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.rapidfuzz / (k + r_idx)
            ent.breakdown.fuzzy_rank = r_idx
            ent.breakdown.fuzzy_score = fz_val
            ent.match_methods.append("rapidfuzz")
            _add_fields(ent, flds)

        for r_idx, (iid, ng_val, flds) in enumerate(ngram_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.char_ngram / (k + r_idx)
            ent.breakdown.ngram_rank = r_idx
            ent.breakdown.ngram_score = ng_val
            ent.match_methods.append("char_3gram")
            _add_fields(ent, flds)

        for r_idx, (iid, cos_val) in enumerate(semantic_hits or [], start=1):
            if not _allowed(iid):
                continue
            ent = _get(iid)
            ent.rrf_score += self._w.semantic_faiss / (k + r_idx)
            ent.breakdown.semantic_rank = r_idx
            ent.breakdown.semantic_cosine = cos_val
            ent.match_methods.append("semantic_faiss")
            _add_fields(ent, ["semantic_embedding"])

        fused_list = list(entries.values())
        for ent in fused_list:
            ent.rrf_score = round(ent.rrf_score, 8)
            ent.breakdown.rrf_score = ent.rrf_score
            ent.match_methods = list(dict.fromkeys(ent.match_methods))

        # Deterministic tie-breaking: descending RRF score, then ascending item_id
        fused_list.sort(key=lambda e: (-e.rrf_score, e.item_id))
        return fused_list
