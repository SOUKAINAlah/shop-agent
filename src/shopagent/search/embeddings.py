"""Encodage de texte en vecteurs avec multilingual-e5-small."""
from __future__ import annotations

import numpy as np
from sentence_transformers import SentenceTransformer

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


class Embedder:
    """Modèle e5 chargé à la première utilisation ; vecteurs normalisés (norme 1)."""

    def __init__(self, model_name: str = "intfloat/multilingual-e5-small") -> None:
        self.model_name = model_name
        self._model: SentenceTransformer | None = None

    @property
    def model(self) -> SentenceTransformer:
        if self._model is None:
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def _encode(self, texts: list[str], batch_size: int, progress: bool) -> np.ndarray:
        return self.model.encode(
            texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=progress
        )

    def encode_queries(self, queries: list[str]) -> np.ndarray:
        """Encode des requêtes (préfixe « query: » exigé par e5)."""
        return self._encode([QUERY_PREFIX + q for q in queries], 32, False)

    def encode_passages(self, texts: list[str], batch_size: int = 32, progress: bool = True) -> np.ndarray:
        """Encode des documents (préfixe « passage: » exigé par e5)."""
        return self._encode([PASSAGE_PREFIX + t for t in texts], batch_size, progress)
