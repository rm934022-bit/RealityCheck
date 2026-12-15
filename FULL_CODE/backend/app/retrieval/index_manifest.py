"""Manifest schema and integrity validator for persisted FAISS indexes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict


class StaleIndexError(RuntimeError):
    """Raised when a persisted FAISS index fails checksum, model, or schema compatibility checks."""


def compute_bytes_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class IndexManifest(BaseModel):
    """Compatibility and integrity manifest persisted alongside each FAISS index."""

    model_config = ConfigDict(extra="forbid")

    index_name: str
    source_checksum_sha256: str
    corpus_content_sha256: str
    sqlite_content_sha256: str = ""
    document_builder_version: str
    embedding_model_id: str
    model_revision: str
    vector_dimension: int
    index_type: str
    vector_count: int
    mapping_sha256: str
    index_sha256: str
    vectors_sha256: str
    build_duration_ms: float
    index_size_bytes: int
    built_at_utc: str

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> IndexManifest:
        if not path.is_file():
            raise StaleIndexError(f"Index manifest missing: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls.model_validate(data)
        except Exception as exc:
            raise StaleIndexError(f"Malformed index manifest {path}: {exc}") from exc

    def validate_compatibility(
        self,
        *,
        expected_source_sha256: str,
        expected_doc_version: str,
        expected_corpus_sha256: str | None = None,
        expected_sqlite_content_sha256: str | None = None,
        expected_model_id: str | None = None,
        expected_model_revision: str | None = None,
        expected_dimension: int | None = None,
        expected_vector_count: int | None = None,
        index_path: Path,
        mapping_path: Path,
        vectors_path: Path,
    ) -> dict[str, Any]:
        """Validate source checksums, model identity, dimensions, and artifact file hashes."""
        if not index_path.is_file() or not mapping_path.is_file() or not vectors_path.is_file():
            raise StaleIndexError(f"One or more index artifact files missing for {self.index_name!r}.")

        if self.source_checksum_sha256 != expected_source_sha256:
            raise StaleIndexError(
                f"Source dataset checksum mismatch for {self.index_name!r}: "
                f"manifest={self.source_checksum_sha256}, current={expected_source_sha256}."
            )
        if expected_corpus_sha256 is not None and self.corpus_content_sha256 != expected_corpus_sha256:
            raise StaleIndexError(
                f"Corpus content fingerprint mismatch for {self.index_name!r}: "
                f"manifest={self.corpus_content_sha256[:12]}, current={expected_corpus_sha256[:12]}."
            )
        if expected_sqlite_content_sha256 is not None and self.sqlite_content_sha256 != expected_sqlite_content_sha256:
            raise StaleIndexError(
                f"SQLite row content fingerprint mismatch for {self.index_name!r}: "
                f"manifest={(self.sqlite_content_sha256 or 'legacy-empty')[:12]}, "
                f"current={expected_sqlite_content_sha256[:12]}."
            )
        if self.document_builder_version != expected_doc_version:
            raise StaleIndexError(
                f"DocumentBuilder version mismatch for {self.index_name!r}: "
                f"manifest={self.document_builder_version}, current={expected_doc_version}."
            )
        if expected_model_id is not None and self.embedding_model_id != expected_model_id:
            raise StaleIndexError(
                f"Embedding model mismatch for {self.index_name!r}: "
                f"manifest={self.embedding_model_id}, active={expected_model_id}."
            )
        if expected_model_revision is not None and self.model_revision != expected_model_revision:
            raise StaleIndexError(
                f"Embedding model revision mismatch for {self.index_name!r}: "
                f"manifest={self.model_revision}, active={expected_model_revision}."
            )
        if expected_dimension is not None and expected_dimension > 0 and self.vector_dimension != expected_dimension:
            raise StaleIndexError(
                f"Vector dimension mismatch for {self.index_name!r}: "
                f"manifest={self.vector_dimension}, active={expected_dimension}."
            )
        if expected_vector_count is not None and self.vector_count != expected_vector_count:
            raise StaleIndexError(
                f"Vector count mismatch for {self.index_name!r}: "
                f"manifest={self.vector_count}, expected={expected_vector_count}."
            )

        actual_idx_sha = compute_bytes_sha256(index_path)
        if actual_idx_sha != self.index_sha256:
            raise StaleIndexError(f"FAISS binary checksum mismatch on {index_path.name}.")

        actual_map_sha = compute_bytes_sha256(mapping_path)
        if actual_map_sha != self.mapping_sha256:
            raise StaleIndexError(f"Vector mapping checksum mismatch on {mapping_path.name}.")

        actual_vec_sha = compute_bytes_sha256(vectors_path)
        if actual_vec_sha != self.vectors_sha256:
            raise StaleIndexError(f"Normalized vector matrix checksum mismatch on {vectors_path.name}.")

        return self.model_dump(mode="json")
