"""Exact FAISS IndexIDMap2(IndexFlatIP) builder, validator, and isolated-process vector scorer."""

from __future__ import annotations

import json
import os
import platform
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.retrieval.document_builder import (
    DOCUMENT_BUILDER_VERSION,
    EmbeddingDocument,
    compute_corpus_sha256,
)
from app.retrieval.embedding_provider import LocalEmbeddingProvider
from app.retrieval.faiss_worker import get_faiss_subprocess_client
from app.retrieval.index_manifest import IndexManifest, StaleIndexError, compute_bytes_sha256

# On macOS arm64, PyTorch and faiss-cpu bundle separate libomp.dylib binaries; running FAISS C++ calls
# inside FaissSubprocessClient prevents loading two OpenMP runtimes into the serving process.
_USE_ISOLATED_FAISS_PROCESS: bool = platform.system() == "Darwin"


@dataclass(frozen=True)
class SemanticHit:
    """Cosine-equivalent inner-product similarity hit."""

    item_id: str
    cosine_score: float


class FaissVectorIndex:
    """Manages an exact cosine-similarity FAISS IndexIDMap2(IndexFlatIP) and normalized matrix."""

    def __init__(self, indexes_dir: Path, index_name: str) -> None:
        self._indexes_dir = indexes_dir.resolve()
        self._name = index_name
        self._faiss_index: Any = None
        self._isolated_ready: bool = False
        self._vectors: np.ndarray | None = None
        self._int_to_item_id: list[str] = []
        self._item_id_to_int: dict[str, int] = {}
        self._manifest: IndexManifest | None = None

    @property
    def index_path(self) -> Path:
        return self._indexes_dir / f"{self._name}.faiss"

    @property
    def vectors_path(self) -> Path:
        return self._indexes_dir / f"{self._name}_vectors.npy"

    @property
    def mapping_path(self) -> Path:
        return self._indexes_dir / f"{self._name}_mapping.json"

    @property
    def manifest_path(self) -> Path:
        return self._indexes_dir / f"{self._name}_manifest.json"

    @property
    def manifest(self) -> IndexManifest | None:
        return self._manifest

    @property
    def is_loaded(self) -> bool:
        has_engine = self._isolated_ready if _USE_ISOLATED_FAISS_PROCESS else (self._faiss_index is not None)
        return has_engine and self._vectors is not None and self._manifest is not None

    @property
    def index_key(self) -> str:
        return f"{self._indexes_dir}::{self._name}"

    def build_and_persist(
        self,
        *,
        documents: list[EmbeddingDocument],
        provider: LocalEmbeddingProvider,
        source_checksum_sha256: str,
        sqlite_content_sha256: str = "",
        batch_size: int = 128,
    ) -> IndexManifest:
        """Embed documents in batches, construct IndexIDMap2(IndexFlatIP), and persist atomically."""
        model_info = provider.load_if_available()
        if not model_info.available:
            raise RuntimeError(
                f"Cannot build FAISS index {self._name!r}: {model_info.unavailable_reason}"
            )

        t0 = time.perf_counter()
        texts = [d.text for d in documents]
        item_ids = [d.item_id for d in documents]
        vectors = provider.encode_texts(texts, batch_size=batch_size)
        dim = int(vectors.shape[1])
        count = int(vectors.shape[0])

        self._indexes_dir.mkdir(parents=True, exist_ok=True)
        pid = os.getpid()
        tmp_faiss = self.index_path.with_name(f"{self._name}.faiss.{pid}.tmp")
        tmp_vecs = self.vectors_path.with_name(f"{self._name}_vectors.{pid}.tmp.npy")
        tmp_map = self.mapping_path.with_name(f"{self._name}_mapping.{pid}.tmp.json")

        if _USE_ISOLATED_FAISS_PROCESS:
            ntotal = get_faiss_subprocess_client().build_index(vectors=vectors, output_path=tmp_faiss)
            if ntotal != count:
                raise RuntimeError(f"FAISS worker wrote {ntotal} vectors, expected {count}.")
            id_index = None
        else:
            import faiss

            base_flat = faiss.IndexFlatIP(dim)
            id_index = faiss.IndexIDMap2(base_flat)
            if count > 0:
                id_index.add_with_ids(vectors, np.arange(count, dtype=np.int64))
            faiss.write_index(id_index, str(tmp_faiss))

        build_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        np.save(str(tmp_vecs), vectors)
        mapping_payload = {
            "index_name": self._name,
            "int_to_item_id": item_ids,
        }
        tmp_map.write_text(json.dumps(mapping_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        os.replace(tmp_faiss, self.index_path)
        os.replace(tmp_vecs, self.vectors_path)
        os.replace(tmp_map, self.mapping_path)

        idx_bytes = self.index_path.stat().st_size + self.vectors_path.stat().st_size
        manifest = IndexManifest(
            index_name=self._name,
            source_checksum_sha256=source_checksum_sha256,
            corpus_content_sha256=compute_corpus_sha256(documents),
            sqlite_content_sha256=sqlite_content_sha256,
            document_builder_version=DOCUMENT_BUILDER_VERSION,
            embedding_model_id=model_info.model_id,
            model_revision=model_info.revision,
            vector_dimension=dim,
            index_type="IndexIDMap2(IndexFlatIP)",
            vector_count=count,
            mapping_sha256=compute_bytes_sha256(self.mapping_path),
            index_sha256=compute_bytes_sha256(self.index_path),
            vectors_sha256=compute_bytes_sha256(self.vectors_path),
            build_duration_ms=build_ms,
            index_size_bytes=idx_bytes,
            built_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        manifest.save(self.manifest_path)

        if _USE_ISOLATED_FAISS_PROCESS:
            get_faiss_subprocess_client().load_index(index_key=self.index_key, index_path=self.index_path)
            self._isolated_ready = True
        else:
            self._faiss_index = id_index
        self._vectors = vectors
        self._int_to_item_id = item_ids
        self._item_id_to_int = {iid: idx for idx, iid in enumerate(item_ids)}
        self._manifest = manifest
        return manifest

    def load_validated(
        self,
        *,
        expected_source_sha256: str,
        provider: LocalEmbeddingProvider | None = None,
        expected_vector_count: int | None = None,
        expected_corpus_sha256: str | None = None,
        expected_sqlite_content_sha256: str | None = None,
        expected_item_ids: list[str] | None = None,
    ) -> IndexManifest:
        """Validate manifest and checksums, then load cached FAISS index."""
        manifest = IndexManifest.load(self.manifest_path)
        model_id: str | None = None
        model_rev: str | None = None
        dim: int | None = None
        if provider is not None and provider.is_available:
            info = provider.info
            model_id = info.model_id
            model_rev = info.revision
            dim = info.dimension

        manifest.validate_compatibility(
            expected_source_sha256=expected_source_sha256,
            expected_doc_version=DOCUMENT_BUILDER_VERSION,
            expected_corpus_sha256=expected_corpus_sha256,
            expected_sqlite_content_sha256=expected_sqlite_content_sha256,
            expected_model_id=model_id,
            expected_model_revision=model_rev,
            expected_dimension=dim,
            expected_vector_count=expected_vector_count,
            index_path=self.index_path,
            mapping_path=self.mapping_path,
            vectors_path=self.vectors_path,
        )

        if self.is_loaded and self._manifest == manifest:
            if expected_item_ids is None or self._int_to_item_id == expected_item_ids:
                return manifest
            raise StaleIndexError(f"Loaded item ID mapping mismatch in {self._name!r}.")

        loaded_vecs = np.load(str(self.vectors_path))
        mapping_obj = json.loads(self.mapping_path.read_text(encoding="utf-8"))
        item_ids: list[str] = mapping_obj["int_to_item_id"]
        if expected_item_ids is not None and item_ids != expected_item_ids:
            raise StaleIndexError(f"Mapping item IDs mismatch with live SQLite rows in {self._name!r}.")

        if _USE_ISOLATED_FAISS_PROCESS:
            ntotal, d = get_faiss_subprocess_client().load_index(
                index_key=self.index_key,
                index_path=self.index_path,
            )
            if ntotal != manifest.vector_count or d != manifest.vector_dimension:
                raise StaleIndexError(f"Loaded FAISS worker dimensions mismatch in {self._name!r}.")
            self._isolated_ready = True
        else:
            import faiss

            loaded_index = faiss.read_index(str(self.index_path))
            if loaded_index.ntotal != manifest.vector_count:
                raise StaleIndexError(f"Loaded vector count mismatch in {self._name!r}.")
            self._faiss_index = loaded_index

        if len(item_ids) != manifest.vector_count:
            raise StaleIndexError(f"Loaded mapping count mismatch in {self._name!r}.")
        if loaded_vecs.shape != (manifest.vector_count, manifest.vector_dimension):
            raise StaleIndexError(f"Loaded numpy matrix shape mismatch in {self._name!r}.")

        self._vectors = np.ascontiguousarray(loaded_vecs, dtype=np.float32)
        self._int_to_item_id = item_ids
        self._item_id_to_int = {iid: idx for idx, iid in enumerate(item_ids)}
        self._manifest = manifest
        return manifest

    def search(
        self,
        query_vector: np.ndarray,
        *,
        limit: int = 50,
        eligible_ids: set[str] | None = None,
    ) -> list[SemanticHit]:
        """Search unrestricted via FAISS IndexIDMap2 (isolated process on macOS), or exact dot-product over subset."""
        if not self.is_loaded or self._vectors is None:
            raise StaleIndexError(f"FAISS index {self._name!r} is not loaded.")

        if eligible_ids is not None and len(eligible_ids) == 0:
            return []

        q_vec = np.ascontiguousarray(query_vector.reshape(1, -1), dtype=np.float32)

        # Unrestricted search: execute directly through FAISS IndexIDMap2
        if eligible_ids is None:
            if _USE_ISOLATED_FAISS_PROCESS:
                raw_hits = get_faiss_subprocess_client().search_index(
                    index_key=self.index_key,
                    index_path=self.index_path,
                    query_vector=q_vec,
                    k=limit,
                )
                return [
                    SemanticHit(
                        item_id=self._int_to_item_id[int_id],
                        cosine_score=round(sc, 6),
                    )
                    for int_id, sc in raw_hits
                ]

            assert self._faiss_index is not None
            k = min(limit, int(self._faiss_index.ntotal))
            if k <= 0:
                return []
            scores, ids = self._faiss_index.search(q_vec, k)
            return [
                SemanticHit(
                    item_id=self._int_to_item_id[int(int_id)],
                    cosine_score=round(float(sc), 6),
                )
                for sc, int_id in zip(scores[0], ids[0])
                if int_id >= 0
            ]

        # Constraint-aware subset search: exact cosine dot-product strictly over eligible_ids
        subset_indices = [
            self._item_id_to_int[iid] for iid in sorted(eligible_ids) if iid in self._item_id_to_int
        ]
        if not subset_indices:
            return []

        idx_arr = np.array(subset_indices, dtype=np.int64)
        sub_mat = self._vectors[idx_arr]
        sims = (sub_mat @ q_vec[0]).astype(np.float64)

        paired = [
            (float(sims[pos]), self._int_to_item_id[int(idx_arr[pos])])
            for pos in range(len(subset_indices))
        ]
        paired.sort(key=lambda x: (-x[0], x[1]))
        return [
            SemanticHit(item_id=iid, cosine_score=round(sc, 6))
            for sc, iid in paired[:limit]
        ]
