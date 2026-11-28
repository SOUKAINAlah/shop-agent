"""Reclassement fin avec un cross-encoder."""
from __future__ import annotations

from sentence_transformers import CrossEncoder


class Reranker:
    """Cross-encoder : lit (requête, document) ensemble, donc plus précis que les vecteurs."""

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_name = model_name
        self._model: CrossEncoder | None = None

    @property
    def model(self) -> CrossEncoder:
        if self._model is None:
            self._model = CrossEncoder(self.model_name, max_length=256)
        return self._model

    def rerank(self, query: str, docs: list[tuple[str, str]], top_k: int) -> list[tuple[str, float]]:
        """docs = [(product_id, search_text)] ; renvoie les top_k [(product_id, score)] décroissants."""
        if not docs:
            return []
        scores = self.model.predict([(query, text) for _, text in docs], show_progress_bar=False)
        ranked = sorted(zip((pid for pid, _ in docs), scores), key=lambda x: x[1], reverse=True)
        return [(pid, float(s)) for pid, s in ranked[:top_k]]
