"""Transactional FTS5 + FAISS synchronization & cache invalidation for the Sandbox catalogue."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.admin.schemas import SandboxSyncStatus
from app.core.exceptions import RealityCheckError
from app.database.connection import open_sqlite_connection, sqlite_session
from app.intelligence.attribute_registry import invalidate_attribute_registry_cache
from app.intelligence.intelligence_service import invalidate_intelligence_service_cache
from app.retrieval import invalidate_retrieval_service_cache
from app.retrieval.document_builder import (
    DOCUMENT_BUILDER_VERSION,
    DocumentBuilder,
    EmbeddingDocument,
    _sha256_str,
    compute_corpus_sha256,
    compute_sqlite_catalogue_fingerprint,
)
from app.retrieval.embedding_provider import get_cached_embedding_provider
from app.retrieval.faiss_worker import get_faiss_subprocess_client
from app.retrieval.index_manifest import IndexManifest, compute_bytes_sha256
from app.retrieval.lexical_search import (
    LexicalSearchEngine,
    _build_product_aliases_text,
    _format_attributes_for_lexical_index,
)
from app.retrieval.normalizer import decompose_camelcase
from app.retrieval.policy_retrieval import POLICY_TOPIC_INDEX_ALIASES
from app.retrieval.semantic_search import SemanticSearchEngine
from app.services.shopping_assistant import invalidate_shopping_assistant_cache

_USE_ISOLATED_FAISS_PROCESS: bool = platform.system() == "Darwin"


def invalidate_catalogue_caches(*, db_path: Path, indexes_dir: Path) -> dict[str, int]:
    """Invalidate every runtime lexicon, registry, retrieval, intelligence, and assistant cache for this namespace."""
    return {
        "attribute_registry": invalidate_attribute_registry_cache(db_path=db_path),
        "retrieval": invalidate_retrieval_service_cache(db_path=db_path, indexes_dir=indexes_dir),
        "intelligence": invalidate_intelligence_service_cache(db_path=db_path, indexes_dir=indexes_dir),
        "assistant": invalidate_shopping_assistant_cache(db_path=db_path, indexes_dir=indexes_dir),
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_single_product_passage(row: sqlite3.Row) -> EmbeddingDocument:
    pid = row["product_id"]
    attrs = json.loads(row["attributes_json"])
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
    if row["product_line"]:
        decomp_line = decompose_camelcase(row["product_line"])
        line_text = (
            f"Product Line: {row['product_line']} ({decomp_line}). "
            if decomp_line != row["product_line"]
            else f"Product Line: {row['product_line']}. "
        )

    attrs_sentence = f"Specifications: {'; '.join(attr_parts)}. " if attr_parts else ""
    passage = (
        f"{row['title']}. "
        f"Brand: {row['brand']}. "
        f"{line_text}"
        f"Category: {row['category']} > {row['sub_category']}. "
        f"{attrs_sentence}"
        f"Details: {row['description']}"
    )
    return EmbeddingDocument(item_id=pid, text=passage, content_sha256=_sha256_str(passage))


class SandboxIndexSyncError(RealityCheckError):
    """Raised when sandbox index synchronization has failed and stale serving is blocked."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="SANDBOX_INDEX_SYNC_FAILED",
            http_status=503,
            details=details,
        )


class SandboxSynchronizer:
    """Keeps sandbox SQLite, FTS5, FAISS, manifests, and in-memory caches strictly in lockstep."""

    def __init__(
        self,
        *,
        sandbox_db_path: Path,
        sandbox_indexes_dir: Path,
        admin_db_path: Path,
        models_dir: Path,
        embedding_model_name: str,
    ) -> None:
        self._db_path = sandbox_db_path.resolve()
        self._indexes_dir = sandbox_indexes_dir.resolve()
        self._admin_db_path = admin_db_path.resolve()
        self._models_dir = models_dir.resolve()
        self._model_name = embedding_model_name
        self._forced_failure_reason: str | None = None

    def set_forced_failure(self, reason: str | None) -> None:
        """Test/diagnostic hook to deterministically simulate an index synchronization failure."""
        self._forced_failure_reason = reason

    def _connect_admin(self) -> sqlite3.Connection:
        self._admin_db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._admin_db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def read_sync_state(self) -> dict[str, Any]:
        if not self._admin_db_path.is_file():
            return {"status": "uninitialized", "revision": 0, "content_fingerprint": "", "steps_completed": []}
        conn = self._connect_admin()
        try:
            row = conn.execute("SELECT * FROM sandbox_sync_status WHERE id = 1").fetchone()
            if row is None:
                return {"status": "uninitialized", "revision": 0, "content_fingerprint": "", "steps_completed": []}
            return {
                "status": row["status"],
                "revision": int(row["revision"]),
                "content_fingerprint": row["content_fingerprint"],
                "last_synced_at_utc": row["last_synced_at_utc"],
                "last_sync_duration_ms": float(row["last_sync_duration_ms"]),
                "steps_completed": json.loads(row["steps_completed_json"]),
                "last_error": row["last_error"],
            }
        except sqlite3.Error:
            return {"status": "uninitialized", "revision": 0, "content_fingerprint": "", "steps_completed": []}
        finally:
            conn.close()

    def write_sync_state(
        self,
        *,
        status: str,
        revision: int,
        fingerprint: str,
        duration_ms: float = 0.0,
        steps: list[str] | None = None,
        last_error: str | None = None,
    ) -> None:
        now = _utc_now_iso()
        conn = self._connect_admin()
        try:
            conn.execute(
                """
                INSERT INTO sandbox_sync_status (
                    id, status, revision, content_fingerprint, last_synced_at_utc,
                    last_sync_duration_ms, steps_completed_json, last_error
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    revision = excluded.revision,
                    content_fingerprint = excluded.content_fingerprint,
                    last_synced_at_utc = excluded.last_synced_at_utc,
                    last_sync_duration_ms = excluded.last_sync_duration_ms,
                    steps_completed_json = excluded.steps_completed_json,
                    last_error = excluded.last_error
                """,
                (
                    status,
                    revision,
                    fingerprint,
                    now if status == "ready" else None,
                    duration_ms,
                    json.dumps(steps or []),
                    last_error,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def _update_fts5_incremental(
        self,
        *,
        upsert_ids: list[str],
        delete_ids: list[str],
        live_cat_fp: str,
        total_products: int,
    ) -> bool:
        lex = LexicalSearchEngine(self._db_path, self._indexes_dir)
        if not lex.fts5_available or not lex.fts_db_path.is_file():
            lex.ensure_built(force_rebuild=True, policy_topic_aliases=POLICY_TOPIC_INDEX_ALIASES)
            return lex.is_index_current()

        with sqlite_session(self._db_path, readonly=True) as src_conn:
            upsert_rows = []
            if upsert_ids:
                placeholders = ", ".join("?" for _ in upsert_ids)
                upsert_rows = src_conn.execute(
                    f"SELECT product_id, title, brand, product_line, sub_category, category, "
                    f"attributes_json, description FROM products WHERE product_id IN ({placeholders})",
                    tuple(upsert_ids),
                ).fetchall()

        fts_conn = open_sqlite_connection(lex.fts_db_path, readonly=False)
        try:
            all_del = list(dict.fromkeys([*delete_ids, *upsert_ids]))
            for pid in all_del:
                fts_conn.execute("DELETE FROM products_fts WHERE product_id = ?", (pid,))

            payload = []
            for r in upsert_rows:
                attrs = json.loads(r["attributes_json"])
                aliases = _build_product_aliases_text(
                    r["title"], r["brand"], r["product_line"], r["sub_category"]
                )
                attrs_txt = _format_attributes_for_lexical_index(attrs)
                payload.append(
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
            if payload:
                fts_conn.executemany(
                    "INSERT INTO products_fts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    payload,
                )
            fts_conn.execute(
                "INSERT OR REPLACE INTO fts_metadata (meta_key, meta_value) VALUES (?, ?)",
                ("sqlite_catalogue_sha256", live_cat_fp),
            )
            fts_conn.execute(
                "INSERT OR REPLACE INTO fts_metadata (meta_key, meta_value) VALUES (?, ?)",
                ("products_count", str(total_products)),
            )
            fts_conn.commit()
        finally:
            fts_conn.close()
        return lex.is_index_current()

    def _update_faiss_incremental(
        self,
        *,
        semantic_upsert_ids: list[str],
        delete_ids: list[str],
        live_cat_fp: str,
        cat_sha: str,
    ) -> None:
        provider = get_cached_embedding_provider(models_dir=self._models_dir, model_name=self._model_name)
        info = provider.load_if_available()
        if not info.available:
            raise RuntimeError(info.unavailable_reason or "Local embedding model is unavailable.")

        index_path = self._indexes_dir / "products.faiss"
        vectors_path = self._indexes_dir / "products_vectors.npy"
        mapping_path = self._indexes_dir / "products_mapping.json"
        manifest_path = self._indexes_dir / "products_manifest.json"

        # If artifacts missing, fallback cleanly to full SemanticSearchEngine rebuild
        if not (index_path.is_file() and vectors_path.is_file() and mapping_path.is_file() and manifest_path.is_file()):
            sem = SemanticSearchEngine(
                db_path=self._db_path,
                indexes_dir=self._indexes_dir,
                models_dir=self._models_dir,
                model_name=self._model_name,
            )
            sem.build_indexes(force_rebuild=True)
            return

        manifest = IndexManifest.load(manifest_path)

        # Fast path when ONLY price/stock/rating changed and vectors/corpus are identical:
        if not semantic_upsert_ids and not delete_ids:
            updated_manifest = manifest.model_copy(
                update={
                    "sqlite_content_sha256": live_cat_fp,
                    "source_checksum_sha256": cat_sha,
                    "built_at_utc": _utc_now_iso(),
                }
            )
            updated_manifest.save(manifest_path)
            return

        t0 = time.perf_counter()
        vectors = np.load(str(vectors_path))
        mapping_obj = json.loads(mapping_path.read_text(encoding="utf-8"))
        item_ids: list[str] = mapping_obj["int_to_item_id"]
        id_to_row = {pid: vectors[idx] for idx, pid in enumerate(item_ids)}

        # Remove deleted rows
        for pid in delete_ids:
            id_to_row.pop(pid, None)

        # Re-encode ONLY changed or newly created product passages (~12 ms each)
        if semantic_upsert_ids:
            placeholders = ", ".join("?" for _ in semantic_upsert_ids)
            with sqlite_session(self._db_path, readonly=True) as conn:
                rows = conn.execute(
                    f"SELECT product_id, title, brand, product_line, category, sub_category, "
                    f"attributes_json, description FROM products WHERE product_id IN ({placeholders})",
                    tuple(semantic_upsert_ids),
                ).fetchall()
            docs = [_build_single_product_passage(r) for r in rows]
            if docs:
                new_vecs = provider.encode_texts([d.text for d in docs], batch_size=32)
                for doc, vec in zip(docs, new_vecs):
                    id_to_row[doc.item_id] = vec

        # Reassemble sorted matrix matching DocumentBuilder.build_product_documents() ORDER BY product_id ASC
        all_docs = DocumentBuilder().build_product_documents(self._db_path)
        sorted_ids = [d.item_id for d in all_docs]
        if any(pid not in id_to_row for pid in sorted_ids):
            # Missing vectors fallback to full build
            sem = SemanticSearchEngine(
                db_path=self._db_path,
                indexes_dir=self._indexes_dir,
                models_dir=self._models_dir,
                model_name=self._model_name,
            )
            sem.build_indexes(force_rebuild=True)
            return

        new_matrix = np.ascontiguousarray(
            np.vstack([id_to_row[pid] for pid in sorted_ids]),
            dtype=np.float32,
        )
        dim = int(new_matrix.shape[1])
        count = int(new_matrix.shape[0])

        pid_proc = os.getpid()
        tmp_faiss = index_path.with_name(f"products.faiss.{pid_proc}.tmp")
        tmp_vecs = vectors_path.with_name(f"products_vectors.{pid_proc}.tmp.npy")
        tmp_map = mapping_path.with_name(f"products_mapping.{pid_proc}.tmp.json")

        index_key = f"{self._indexes_dir}::products"
        if _USE_ISOLATED_FAISS_PROCESS:
            ntotal = get_faiss_subprocess_client().build_index(vectors=new_matrix, output_path=tmp_faiss)
            if ntotal != count:
                raise RuntimeError(f"FAISS worker wrote {ntotal} vectors, expected {count}.")
        else:
            import faiss

            base_flat = faiss.IndexFlatIP(dim)
            id_index = faiss.IndexIDMap2(base_flat)
            if count > 0:
                id_index.add_with_ids(new_matrix, np.arange(count, dtype=np.int64))
            faiss.write_index(id_index, str(tmp_faiss))

        np.save(str(tmp_vecs), new_matrix)
        tmp_map.write_text(
            json.dumps({"index_name": "products", "int_to_item_id": sorted_ids}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_faiss, index_path)
        os.replace(tmp_vecs, vectors_path)
        os.replace(tmp_map, mapping_path)

        build_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        idx_bytes = index_path.stat().st_size + vectors_path.stat().st_size
        new_manifest = IndexManifest(
            index_name="products",
            source_checksum_sha256=cat_sha,
            corpus_content_sha256=compute_corpus_sha256(all_docs),
            sqlite_content_sha256=live_cat_fp,
            document_builder_version=DOCUMENT_BUILDER_VERSION,
            embedding_model_id=info.model_id,
            model_revision=info.revision,
            vector_dimension=dim,
            index_type="IndexIDMap2(IndexFlatIP)",
            vector_count=count,
            mapping_sha256=compute_bytes_sha256(mapping_path),
            index_sha256=compute_bytes_sha256(index_path),
            vectors_sha256=compute_bytes_sha256(vectors_path),
            build_duration_ms=build_ms,
            index_size_bytes=idx_bytes,
            built_at_utc=_utc_now_iso(),
        )
        new_manifest.save(manifest_path)

        if _USE_ISOLATED_FAISS_PROCESS:
            get_faiss_subprocess_client().load_index(index_key=index_key, index_path=index_path)

    def synchronize(
        self,
        *,
        revision: int,
        fts_upsert_ids: list[str] | None = None,
        semantic_upsert_ids: list[str] | None = None,
        delete_ids: list[str] | None = None,
        force_full_rebuild: bool = False,
    ) -> SandboxSyncStatus:
        """Execute Steps 3–9 of dynamic retrieval synchronization with fail-closed verification."""
        t0 = time.perf_counter()
        steps: list[str] = ["sqlite_committed"]
        live_cat_fp = compute_sqlite_catalogue_fingerprint(self._db_path)

        self.write_sync_state(
            status="syncing",
            revision=revision,
            fingerprint=live_cat_fp,
            steps=steps,
            last_error=None,
        )

        try:
            if self._forced_failure_reason:
                raise RuntimeError(self._forced_failure_reason)

            with sqlite_session(self._db_path, readonly=True) as conn:
                total_products = int(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0])
                row = conn.execute(
                    "SELECT meta_value FROM dataset_metadata WHERE meta_key = 'sha256_catalogue_csv'"
                ).fetchone()
                cat_sha = row["meta_value"] if row else ""

            # Step 3: FTS5 update/rebuild
            lex = LexicalSearchEngine(self._db_path, self._indexes_dir)
            if force_full_rebuild:
                lex.ensure_built(force_rebuild=True, policy_topic_aliases=POLICY_TOPIC_INDEX_ALIASES)
                fts_ok = lex.is_index_current()
            else:
                fts_ok = self._update_fts5_incremental(
                    upsert_ids=fts_upsert_ids or [],
                    delete_ids=delete_ids or [],
                    live_cat_fp=live_cat_fp,
                    total_products=total_products,
                )
            if not fts_ok:
                raise RuntimeError("FTS5 lexical index consistency verification failed after mutation.")
            steps.append("fts5_updated")

            # Step 4 & 5: FAISS embeddings, ID mapping, manifest fingerprints
            if force_full_rebuild:
                sem = SemanticSearchEngine(
                    db_path=self._db_path,
                    indexes_dir=self._indexes_dir,
                    models_dir=self._models_dir,
                    model_name=self._model_name,
                )
                sem.build_indexes(force_rebuild=True)
            else:
                self._update_faiss_incremental(
                    semantic_upsert_ids=semantic_upsert_ids or [],
                    delete_ids=delete_ids or [],
                    live_cat_fp=live_cat_fp,
                    cat_sha=cat_sha,
                )
            steps.append("faiss_and_manifest_updated")

            # Step 6 & 7: Invalidate stale caches before final verification check
            invalidate_catalogue_caches(db_path=self._db_path, indexes_dir=self._indexes_dir)
            steps.append("runtime_caches_invalidated")

            # Step 8 & 9: Verify FAISS & FTS5 strictly agree with SQLite fingerprint
            sem_check = SemanticSearchEngine(
                db_path=self._db_path,
                indexes_dir=self._indexes_dir,
                models_dir=self._models_dir,
                model_name=self._model_name,
            )
            if not sem_check.ensure_loaded():
                raise RuntimeError(f"FAISS validation failed after sync: {sem_check.last_error}")
            steps.append("index_consistency_verified")

            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.write_sync_state(
                status="ready",
                revision=revision,
                fingerprint=live_cat_fp,
                duration_ms=dur_ms,
                steps=steps,
                last_error=None,
            )
            return self.get_status()

        except Exception as exc:
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            err_msg = str(exc)
            invalidate_catalogue_caches(db_path=self._db_path, indexes_dir=self._indexes_dir)
            self.write_sync_state(
                status="failed",
                revision=revision,
                fingerprint=live_cat_fp,
                duration_ms=dur_ms,
                steps=steps,
                last_error=err_msg,
            )
            return self.get_status()

    def get_status(self) -> SandboxSyncStatus:
        state = self.read_sync_state()
        if not self._db_path.is_file():
            return SandboxSyncStatus(
                status="uninitialized",
                revision=0,
                content_fingerprint="",
                product_count=0,
                fts5_current=False,
                faiss_current=False,
                fts5_product_count=0,
                faiss_vector_count=0,
            )

        with sqlite_session(self._db_path, readonly=True) as conn:
            prod_cnt = int(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0])

        lex = LexicalSearchEngine(self._db_path, self._indexes_dir)
        fts_curr = lex.is_index_current()
        fts_stats = lex.stats() if lex.fts_db_path.is_file() else {"products_fts_count": 0}

        faiss_curr = False
        faiss_cnt = 0
        manifest_path = self._indexes_dir / "products_manifest.json"
        if manifest_path.is_file():
            try:
                man = json.loads(manifest_path.read_text(encoding="utf-8"))
                faiss_cnt = int(man.get("vector_count", 0))
            except Exception:
                faiss_cnt = 0

        if state["status"] == "ready":
            sem = SemanticSearchEngine(
                db_path=self._db_path,
                indexes_dir=self._indexes_dir,
                models_dir=self._models_dir,
                model_name=self._model_name,
            )
            faiss_curr = sem.ensure_loaded()
            if not fts_curr or not faiss_curr:
                state = {**state, "status": "failed", "last_error": sem.last_error or "Index fingerprint drift detected."}

        return SandboxSyncStatus(
            status=state["status"],
            revision=state["revision"],
            content_fingerprint=state["content_fingerprint"],
            product_count=prod_cnt,
            fts5_current=fts_curr,
            faiss_current=faiss_curr,
            fts5_product_count=int(fts_stats.get("products_fts_count", 0)),
            faiss_vector_count=faiss_cnt,
            last_synced_at_utc=state.get("last_synced_at_utc"),
            last_sync_duration_ms=float(state.get("last_sync_duration_ms", 0.0)),
            steps_completed=list(state.get("steps_completed", [])),
            last_error=state.get("last_error"),
        )

    def assert_ready(self) -> None:
        """Fail closed if sandbox index synchronization failed or drifted."""
        st = self.get_status()
        if st.status != "ready":
            raise SandboxIndexSyncError(
                "Sandbox search indexes are rebuilding or synchronization failed; "
                "stale product recommendations are blocked.",
                details={
                    "sync_status": st.status,
                    "fts5_current": st.fts5_current,
                    "faiss_current": st.faiss_current,
                    "last_error": st.last_error,
                },
            )
