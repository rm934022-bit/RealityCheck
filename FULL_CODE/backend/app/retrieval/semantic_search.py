"""Semantic retrieval service coordinating offline embeddings and validated FAISS indexes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.database.connection import sqlite_session
from app.retrieval.document_builder import DocumentBuilder
from app.retrieval.embedding_provider import LocalEmbeddingProvider, get_cached_embedding_provider
from app.retrieval.faiss_index import FaissVectorIndex, SemanticHit
from app.retrieval.index_manifest import IndexManifest, StaleIndexError


@dataclass(frozen=True)
class SemanticQueryOutcome:
    """Timed semantic search results separating query embedding latency from vector search latency."""

    hits: list[SemanticHit]
    query_embedding_ms: float
    vector_search_ms: float
    available: bool
    warning: str | None = None


class SemanticSearchEngine:
    """Offline semantic search over product and policy FAISS indexes with strict manifest validation."""

    def __init__(
        self,
        *,
        db_path: Path,
        indexes_dir: Path,
        models_dir: Path,
        model_name: str = "all-MiniLM-L6-v2",
    ) -> None:
        self._db_path = db_path.resolve()
        self._indexes_dir = indexes_dir.resolve()
        self._provider: LocalEmbeddingProvider = get_cached_embedding_provider(
            models_dir=models_dir,
            model_name=model_name,
        )
        self._product_index = FaissVectorIndex(self._indexes_dir, "products")
        self._policy_index = FaissVectorIndex(self._indexes_dir, "policies")
        self._doc_builder = DocumentBuilder()
        self._last_error: str | None = None

    @property
    def provider(self) -> LocalEmbeddingProvider:
        return self._provider

    @property
    def product_manifest(self) -> IndexManifest | None:
        return self._product_index.manifest

    @property
    def policy_manifest(self) -> IndexManifest | None:
        return self._policy_index.manifest

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def _source_metadata(self) -> tuple[str, str, int, int]:
        with sqlite_session(self._db_path, readonly=True) as conn:
            m_rows = conn.execute("SELECT meta_key, meta_value FROM dataset_metadata").fetchall()
            meta = {r["meta_key"]: r["meta_value"] for r in m_rows}
            p_cnt = int(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0])
            sub_cnt = int(conn.execute("SELECT COUNT(*) FROM policy_sections WHERE is_parent = 0").fetchone()[0])
        return (
            meta.get("sha256_catalogue_csv", ""),
            meta.get("sha256_policy_md", ""),
            p_cnt,
            sub_cnt,
        )

    def build_indexes(self, *, force_rebuild: bool = False, batch_size: int = 128) -> dict[str, Any]:
        """Build product and policy FAISS indexes when missing, stale, or force_rebuild=True."""
        info = self._provider.load_if_available()
        if not info.available:
            raise RuntimeError(info.unavailable_reason or "Local embedding model is unavailable.")

        cat_sha, pol_sha, p_cnt, sub_cnt = self._source_metadata()

        if not force_rebuild:
            try:
                p_man = self._product_index.load_validated(
                    expected_source_sha256=cat_sha,
                    provider=self._provider,
                    expected_vector_count=p_cnt,
                )
                pol_man = self._policy_index.load_validated(
                    expected_source_sha256=pol_sha,
                    provider=self._provider,
                    expected_vector_count=sub_cnt,
                )
                self._last_error = None
                return {
                    "rebuilt": False,
                    "products_manifest": p_man.model_dump(mode="json"),
                    "policies_manifest": pol_man.model_dump(mode="json"),
                }
            except StaleIndexError:
                pass

        prod_docs = self._doc_builder.build_product_documents(self._db_path)
        pol_docs = self._doc_builder.build_policy_documents(self._db_path)

        p_man = self._product_index.build_and_persist(
            documents=prod_docs,
            provider=self._provider,
            source_checksum_sha256=cat_sha,
            batch_size=batch_size,
        )
        pol_man = self._policy_index.build_and_persist(
            documents=pol_docs,
            provider=self._provider,
            source_checksum_sha256=pol_sha,
            batch_size=batch_size,
        )
        self._last_error = None
        return {
            "rebuilt": True,
            "products_manifest": p_man.model_dump(mode="json"),
            "policies_manifest": pol_man.model_dump(mode="json"),
        }

    def ensure_loaded(self) -> bool:
        """Validate and load persisted FAISS indexes without rebuilding on startup if unavailable/stale."""
        if not self._provider.is_available:
            self._last_error = self._provider.info.unavailable_reason
            return False

        cat_sha, pol_sha, p_cnt, sub_cnt = self._source_metadata()
        try:
            self._product_index.load_validated(
                expected_source_sha256=cat_sha,
                provider=self._provider,
                expected_vector_count=p_cnt,
            )
            self._policy_index.load_validated(
                expected_source_sha256=pol_sha,
                provider=self._provider,
                expected_vector_count=sub_cnt,
            )
            self._last_error = None
            return True
        except StaleIndexError as exc:
            self._last_error = str(exc)
            return False

    def search_products(
        self,
        query_text: str,
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
    ) -> SemanticQueryOutcome:
        if not query_text.strip():
            return SemanticQueryOutcome(
                hits=[],
                query_embedding_ms=0.0,
                vector_search_ms=0.0,
                available=self.ensure_loaded(),
            )
        if not self.ensure_loaded():
            return SemanticQueryOutcome(
                hits=[],
                query_embedding_ms=0.0,
                vector_search_ms=0.0,
                available=False,
                warning=self._last_error or "Semantic index unavailable.",
            )

        t_emb = time.perf_counter()
        q_vec = self._provider.encode_texts([query_text], batch_size=1)[0]
        emb_ms = round((time.perf_counter() - t_emb) * 1000.0, 3)

        t_vec = time.perf_counter()
        hits = self._product_index.search(q_vec, limit=limit, eligible_ids=eligible_ids)
        vec_ms = round((time.perf_counter() - t_vec) * 1000.0, 3)

        return SemanticQueryOutcome(
            hits=hits,
            query_embedding_ms=emb_ms,
            vector_search_ms=vec_ms,
            available=True,
        )

    def search_policies(
        self,
        query_text: str,
        *,
        limit: int = 10,
    ) -> SemanticQueryOutcome:
        if not query_text.strip():
            return SemanticQueryOutcome(
                hits=[],
                query_embedding_ms=0.0,
                vector_search_ms=0.0,
                available=self.ensure_loaded(),
            )
        if not self.ensure_loaded():
            return SemanticQueryOutcome(
                hits=[],
                query_embedding_ms=0.0,
                vector_search_ms=0.0,
                available=False,
                warning=self._last_error or "Policy semantic index unavailable.",
            )

        t_emb = time.perf_counter()
        q_vec = self._provider.encode_texts([query_text], batch_size=1)[0]
        emb_ms = round((time.perf_counter() - t_emb) * 1000.0, 3)

        t_vec = time.perf_counter()
        hits = self._policy_index.search(q_vec, limit=limit, eligible_ids=None)
        vec_ms = round((time.perf_counter() - t_vec) * 1000.0, 3)

        return SemanticQueryOutcome(
            hits=hits,
            query_embedding_ms=emb_ms,
            vector_search_ms=vec_ms,
            available=True,
        )
