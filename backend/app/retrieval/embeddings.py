from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np

from backend.app.core.config import get_settings, is_vercel_runtime


class BaseEmbedder(ABC):
    dimension: int
    model_name: str

    @abstractmethod
    def encode(self, texts: List[str]) -> np.ndarray:
        """Encode texts into L2-normalized float32 embeddings of shape (N, dimension)."""


class HashingFallbackEmbedder(BaseEmbedder):
    """Deterministic local n-gram embedder used in serverless or offline environments without torch."""

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension
        self.model_name = "deterministic-char-word-hashing"

    def encode(self, texts: List[str]) -> np.ndarray:
        mat = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            clean = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
            tokens = clean.split()
            features: List[str] = list(tokens)
            for i in range(len(tokens) - 1):
                features.append(f"{tokens[i]}_{tokens[i+1]}")
            for tok in tokens:
                if len(tok) >= 3:
                    for j in range(len(tok) - 2):
                        features.append(tok[j : j + 3])
            for feat in features:
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                h = int.from_bytes(digest, "little")
                bucket = h % self.dimension
                sign = 1.0 if ((h >> 63) & 1) == 0 else -1.0
                mat[row_idx, bucket] += sign
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 1e-12:
                mat[row_idx] /= norm
        return mat


class SentenceTransformerEmbedder(BaseEmbedder):
    """Sentence-Transformers dense encoder supporting local organiser paths or HF models."""

    def __init__(self, model_name_or_path: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name_or_path, device="cpu")
        if hasattr(self._model, "get_embedding_dimension"):
            self.dimension = int(self._model.get_embedding_dimension())
        else:
            self.dimension = int(self._model.get_sentence_embedding_dimension())
        self.model_name = model_name_or_path

    def encode(self, texts: List[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        arr = self._model.encode(
            texts,
            batch_size=32,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(arr, dtype=np.float32)


@lru_cache(maxsize=4)
def get_embedder(
    backend: Optional[str] = None,
    model_name: Optional[str] = None,
    model_path: Optional[str] = None,
) -> BaseEmbedder:
    settings = get_settings()
    active_backend = (backend or settings.embedding_backend).lower().strip()
    resolved_path = (model_path or settings.embedding_model_path).strip()
    resolved_name = (model_name or settings.embedding_model_name).strip()

    if active_backend == "hashing" or (active_backend == "auto" and is_vercel_runtime()):
        return HashingFallbackEmbedder(dimension=settings.embedding_dimension)

    target = resolved_path if (resolved_path and Path(resolved_path).exists()) else resolved_name
    try:
        return SentenceTransformerEmbedder(target)
    except Exception:
        if active_backend == "auto":
            return HashingFallbackEmbedder(dimension=settings.embedding_dimension)
        raise
