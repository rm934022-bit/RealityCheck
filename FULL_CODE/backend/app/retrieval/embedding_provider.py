"""Offline local embedding model provider inspecting actual runtime dimensions and metadata."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

# Official recommended models and licences from FULL_CODE/docs/MODELS.md & download_models.py
KNOWN_MODEL_SPECS: dict[str, dict[str, str]] = {
    "all-MiniLM-L6-v2": {
        "repo_id": "sentence-transformers/all-MiniLM-L6-v2",
        "pinned_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "licence": "Apache-2.0",
    },
    "paraphrase-multilingual-MiniLM-L12-v2": {
        "repo_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "pinned_revision": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
        "licence": "Apache-2.0",
    },
}


@dataclass(frozen=True)
class EmbeddingModelInfo:
    """Verified runtime metadata for a locally cached embedding model."""

    model_id: str
    local_dir: str
    revision: str
    dimension: int
    licence: str
    device: str
    load_time_ms: float
    available: bool
    unavailable_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "local_dir": self.local_dir,
            "revision": self.revision,
            "dimension": self.dimension,
            "licence": self.licence,
            "device": self.device,
            "load_time_ms": self.load_time_ms,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
        }


class LocalEmbeddingProvider:
    """Loads locally cached SentenceTransformer models strictly offline without network calls."""

    def __init__(
        self,
        models_dir: Path,
        model_name: str = "all-MiniLM-L6-v2",
        device: str = "cpu",
    ) -> None:
        self._models_dir = models_dir.resolve()
        self._model_name = model_name
        self._device = device
        self._model: Any = None
        self._info: EmbeddingModelInfo | None = None
        self._encode_lock = threading.RLock()

    @property
    def model_dir(self) -> Path:
        return self._models_dir / self._model_name

    def load_if_available(self) -> EmbeddingModelInfo:
        """Load the cached model once (thread-safely) and inspect its actual embedding dimension."""
        if self._info is not None:
            return self._info
        with self._encode_lock:
            if self._info is not None:
                return self._info
            return self._load_locked()

    def _load_locked(self) -> EmbeddingModelInfo:

        target_dir = self.model_dir
        spec = KNOWN_MODEL_SPECS.get(self._model_name, {})
        repo_id = spec.get("repo_id", self._model_name)
        revision = spec.get("pinned_revision", "local-unpinned")
        licence = spec.get("licence", "declare-in-MODELS.md")

        meta_file = target_dir / "realitycheck_model_meta.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                repo_id = meta.get("repo_id", repo_id)
                revision = meta.get("revision", revision)
                licence = meta.get("licence", licence)
            except (OSError, json.JSONDecodeError):
                pass

        required_weights = target_dir / "model.safetensors"
        required_cfg = target_dir / "config.json"
        if not target_dir.is_dir() or not required_cfg.is_file() or not required_weights.is_file():
            self._info = EmbeddingModelInfo(
                model_id=repo_id,
                local_dir=str(target_dir),
                revision=revision,
                dimension=0,
                licence=licence,
                device=self._device,
                load_time_ms=0.0,
                available=False,
                unavailable_reason=f"Local cached model files not found in {target_dir}.",
            )
            return self._info

        # Enforce offline environment flags (FAISS runs in an isolated subprocess on macOS so no KMP_DUPLICATE_LIB_OK hack is needed)
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

        try:
            import torch

            torch.set_num_threads(1)
            from sentence_transformers import SentenceTransformer

            t0 = time.perf_counter()
            model = SentenceTransformer(
                str(target_dir),
                device=self._device,
                local_files_only=True,
            )
            load_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            # Dynamically inspect dimension directly from the loaded model
            probe = model.encode(["dimension probe"], normalize_embeddings=True, convert_to_numpy=True)
            actual_dim = int(probe.shape[1])
            actual_device = str(model.device)

            self._model = model
            self._info = EmbeddingModelInfo(
                model_id=repo_id,
                local_dir=str(target_dir),
                revision=revision,
                dimension=actual_dim,
                licence=licence,
                device=actual_device,
                load_time_ms=load_ms,
                available=True,
            )
        except Exception as exc:
            self._model = None
            self._info = EmbeddingModelInfo(
                model_id=repo_id,
                local_dir=str(target_dir),
                revision=revision,
                dimension=0,
                licence=licence,
                device=self._device,
                load_time_ms=0.0,
                available=False,
                unavailable_reason=f"Failed to load local embedding model: {type(exc).__name__}: {exc}",
            )
        return self._info

    @property
    def is_available(self) -> bool:
        return self.load_if_available().available

    @property
    def info(self) -> EmbeddingModelInfo:
        return self.load_if_available()

    def encode_texts(self, texts: list[str], *, batch_size: int = 128) -> np.ndarray:
        """Encode texts into L2-normalized float32 vectors."""
        info = self.load_if_available()
        if not info.available or self._model is None:
            raise RuntimeError(info.unavailable_reason or "Embedding model unavailable.")
        if not texts:
            return np.zeros((0, info.dimension), dtype=np.float32)

        with self._encode_lock:
            vectors = self._model.encode(
                texts,
                batch_size=batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        arr = np.asarray(vectors, dtype=np.float32)
        # Guarantee exact L2 unit normalization for cosine-equivalent inner product
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        return np.ascontiguousarray(arr / norms, dtype=np.float32)


_PROVIDER_CACHE: dict[tuple[str, str, str], LocalEmbeddingProvider] = {}


def get_cached_embedding_provider(
    models_dir: Path,
    model_name: str = "all-MiniLM-L6-v2",
    device: str = "cpu",
) -> LocalEmbeddingProvider:
    """Reuse loaded embedding models across requests and engines."""
    key = (str(models_dir.resolve()), model_name, device)
    if key not in _PROVIDER_CACHE:
        _PROVIDER_CACHE[key] = LocalEmbeddingProvider(
            models_dir=models_dir,
            model_name=model_name,
            device=device,
        )
    return _PROVIDER_CACHE[key]
