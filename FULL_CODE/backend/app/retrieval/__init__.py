"""RealityCheck 2.0 Phase 2 Hybrid Retrieval Package and Cached Engine Coordinator."""

from __future__ import annotations

import threading
from pathlib import Path

from app.core.exceptions import DatabaseNotReadyError
from app.retrieval.contracts import (
    PolicyRetrievalQuery,
    PolicyRetrievalResult,
    RetrievalQuery,
    RetrievalResult,
    RetrievalStatusResponse,
)
from app.retrieval.policy_retrieval import POLICY_TOPIC_INDEX_ALIASES, PolicyRetrievalEngine
from app.retrieval.product_retrieval import ProductRetrievalEngine


class RetrievalService:
    """Transport-independent coordinator reusing loaded lexicon, FTS5, embedding model, and FAISS indexes."""

    def __init__(
        self,
        *,
        db_path: Path,
        indexes_dir: Path,
        models_dir: Path,
        embedding_model_name: str = "all-MiniLM-L6-v2",
    ) -> None:
        self._db_path = db_path.resolve()
        self._indexes_dir = indexes_dir.resolve()
        self._models_dir = models_dir.resolve()
        self._model_name = embedding_model_name
        self._product_engine: ProductRetrievalEngine | None = None
        self._policy_engine: PolicyRetrievalEngine | None = None
        self._init_lock = threading.RLock()

    def _ensure_engines(self) -> tuple[ProductRetrievalEngine, PolicyRetrievalEngine]:
        if self._product_engine is not None and self._policy_engine is not None:
            return self._product_engine, self._policy_engine
        with self._init_lock:
            if not self._db_path.is_file():
                raise DatabaseNotReadyError(
                    f"SQLite database does not exist at {self._db_path}. Run scripts/prepare_data.py first.",
                    details={"db_path": str(self._db_path)},
                )
            if self._product_engine is None:
                self._product_engine = ProductRetrievalEngine(
                    db_path=self._db_path,
                    indexes_dir=self._indexes_dir,
                    models_dir=self._models_dir,
                    embedding_model_name=self._model_name,
                )
                self._product_engine.lexical_engine.ensure_built(
                    policy_topic_aliases=POLICY_TOPIC_INDEX_ALIASES
                )
            if self._policy_engine is None:
                self._policy_engine = PolicyRetrievalEngine(
                    db_path=self._db_path,
                    indexes_dir=self._indexes_dir,
                    models_dir=self._models_dir,
                    embedding_model_name=self._model_name,
                )
            return self._product_engine, self._policy_engine

    @property
    def product_engine(self) -> ProductRetrievalEngine:
        prod_eng, _ = self._ensure_engines()
        return prod_eng

    @property
    def policy_engine(self) -> PolicyRetrievalEngine:
        _, pol_eng = self._ensure_engines()
        return pol_eng

    def retrieve_products(self, query: RetrievalQuery) -> RetrievalResult:
        prod_eng, _ = self._ensure_engines()
        return prod_eng.retrieve(query)

    def retrieve_policies(self, query: PolicyRetrievalQuery) -> PolicyRetrievalResult:
        _, pol_eng = self._ensure_engines()
        return pol_eng.retrieve(query)

    def status(self) -> RetrievalStatusResponse:
        prod_eng, _ = self._ensure_engines()
        lex_stats = prod_eng.lexicon.stats()
        fts_stats = prod_eng.lexical_engine.stats()
        sem_eng = prod_eng.semantic_engine
        sem_ok = sem_eng.ensure_loaded()
        model_info = sem_eng.provider.info

        active_mode = "hybrid_constrained" if sem_ok else "hybrid_constrained_lexical_fuzzy_fallback"
        return RetrievalStatusResponse(
            ready=True,
            active_retrieval_mode=active_mode,
            product_count=lex_stats["total_products"],
            policy_subsection_count=30,
            lexicon_ready=(lex_stats["total_products"] > 0),
            lexicon_stats=lex_stats,
            fts5_available=prod_eng.lexical_engine.fts5_available,
            product_fts5_indexed=fts_stats["products_fts_count"],
            policy_fts5_indexed=fts_stats["policies_fts_count"],
            semantic_available=sem_ok,
            embedding_model=model_info.to_dict(),
            product_faiss_manifest=sem_eng.product_manifest.model_dump(mode="json")
            if sem_eng.product_manifest
            else None,
            policy_faiss_manifest=sem_eng.policy_manifest.model_dump(mode="json")
            if sem_eng.policy_manifest
            else None,
        )


_SERVICE_CACHE: dict[tuple[str, str, str, str], RetrievalService] = {}
_SERVICE_CACHE_LOCK = threading.Lock()


def get_cached_retrieval_service(
    *,
    db_path: Path,
    indexes_dir: Path,
    models_dir: Path,
    embedding_model_name: str = "all-MiniLM-L6-v2",
) -> RetrievalService:
    """Return a cached RetrievalService bound to the given database, index, and model directories."""
    key = (
        str(db_path.resolve()),
        str(indexes_dir.resolve()),
        str(models_dir.resolve()),
        embedding_model_name,
    )
    if key not in _SERVICE_CACHE:
        with _SERVICE_CACHE_LOCK:
            if key not in _SERVICE_CACHE:
                _SERVICE_CACHE[key] = RetrievalService(
                    db_path=db_path,
                    indexes_dir=indexes_dir,
                    models_dir=models_dir,
                    embedding_model_name=embedding_model_name,
                )
    return _SERVICE_CACHE[key]


def invalidate_retrieval_service_cache(
    *,
    db_path: Path | None = None,
    indexes_dir: Path | None = None,
) -> int:
    """Evict cached RetrievalService instances whose db_path or indexes_dir changed."""
    with _SERVICE_CACHE_LOCK:
        if db_path is None and indexes_dir is None:
            n = len(_SERVICE_CACHE)
            _SERVICE_CACHE.clear()
            return n
        db_s = str(db_path.resolve()) if db_path is not None else None
        idx_s = str(indexes_dir.resolve()) if indexes_dir is not None else None
        victim_keys = [
            k
            for k in _SERVICE_CACHE
            if (db_s is None or k[0] == db_s) and (idx_s is None or k[1] == idx_s)
        ]
        for k in victim_keys:
            _SERVICE_CACHE.pop(k, None)
        return len(victim_keys)
