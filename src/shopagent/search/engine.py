"""Point d'entrée unique de la recherche : SearchEngine.search().

Utilisé par l'agent, le serveur MCP et l'évaluation.
"""
from __future__ import annotations

import time
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from shopagent.config import ROOT, load_config
from shopagent.search.bm25 import BM25Index
from shopagent.search.embeddings import Embedder
from shopagent.search.filters import SearchFilters
from shopagent.search.hybrid import reciprocal_rank_fusion
from shopagent.search.reranker import Reranker
from shopagent.search.vector_store import VectorStore

Mode = Literal["A", "B"]
CANDIDATES = 50  # candidats pris dans chaque recherche (vectorielle, BM25) en mode B
RERANK_POOL = 30  # candidats envoyés au cross-encoder après fusion


class SearchResult(BaseModel):
    """Un produit trouvé, avec son score (l'échelle dépend du mode)."""

    product_id: str
    title: str
    price: float
    category: str
    rating: float
    score: float


class Product(BaseModel):
    """Fiche complète d'un produit."""

    product_id: str
    title: str
    price: float
    average_rating: float
    rating_number: int
    store: str | None
    category: str
    category_path: str
    features: list[str]
    description: str
    image_url: str | None


class SearchEngine:
    """Charge catalogue, index et modèles une seule fois, puis répond aux recherches."""

    def __init__(self) -> None:
        cfg = load_config()
        paths, search_cfg = cfg["paths"], cfg["search"]
        self.df = pd.read_parquet(ROOT / paths["processed"] / "catalog.parquet")
        self._by_id = self.df.set_index("product_id", drop=False)
        self.embedder = Embedder(search_cfg["embedding_model"])
        self.store = VectorStore(ROOT / paths["index"] / "chroma", search_cfg["collection"])
        self.bm25 = BM25Index(self.df)
        self.reranker = Reranker(search_cfg["reranker_model"])
        self.last_timings: dict[str, float] = {}

    def search(
        self, query: str, filters: SearchFilters | None = None, mode: Mode = "B", k: int = 10,
        rerank: bool = True,
    ) -> list[SearchResult]:
        """Recherche les k meilleurs produits. Les latences (ms) sont dans `last_timings`.

        `rerank=False` (mode B seulement) garde l'ordre de la fusion RRF : sert à l'évaluation.
        """
        results, self.last_timings = self.search_with_timings(query, filters, mode, k, rerank)
        return results

    def search_with_timings(
        self, query: str, filters: SearchFilters | None = None, mode: Mode = "B", k: int = 10,
        rerank: bool = True,
    ) -> tuple[list[SearchResult], dict[str, float]]:
        """Comme search(), mais renvoie aussi les latences (ms) de chaque étape."""
        if mode not in ("A", "B"):
            raise ValueError(f"mode inconnu: {mode!r} (attendu 'A' ou 'B')")
        timings: dict[str, float] = {}
        t_start = time.perf_counter()

        def timed(name: str, fn):
            t0 = time.perf_counter()
            out = fn()
            timings[name] = round((time.perf_counter() - t0) * 1000, 1)
            return out

        qvec = timed("embed_query", lambda: self.embedder.encode_queries([query])[0])
        if mode == "A":
            ranked = timed("vector_search", lambda: self.store.search(qvec, k, filters))
        else:
            vec = timed("vector_search", lambda: self.store.search(qvec, CANDIDATES, filters))
            lex = timed("bm25_search", lambda: self.bm25.search(query, CANDIDATES, filters))
            fused = timed(
                "rrf", lambda: reciprocal_rank_fusion([[p for p, _ in vec], [p for p, _ in lex]])
            )
            if rerank:
                pool = [(pid, self._by_id.at[pid, "search_text"]) for pid, _ in fused[:RERANK_POOL]]
                ranked = timed("rerank", lambda: self.reranker.rerank(query, pool, k))
            else:
                ranked = fused

        results = [self._to_result(pid, score) for pid, score in ranked[:k]]
        timings["total"] = round((time.perf_counter() - t_start) * 1000, 1)
        return results, timings

    def _to_result(self, product_id: str, score: float) -> SearchResult:
        row = self._by_id.loc[product_id]
        return SearchResult(
            product_id=product_id,
            title=row["title"],
            price=float(row["price"]),
            category=row["category"],
            rating=float(row["average_rating"]),
            score=float(score),
        )

    def get_product(self, product_id: str) -> Product | None:
        """Fiche complète d'un produit, ou None s'il n'existe pas."""
        if product_id not in self._by_id.index:
            return None
        row = self._by_id.loc[product_id].to_dict()
        row["features"] = list(row["features"])
        row["rating_number"] = int(row["rating_number"])
        row.pop("search_text", None)
        return Product(**row)
