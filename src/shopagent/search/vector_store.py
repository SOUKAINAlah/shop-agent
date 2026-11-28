"""Index vectoriel ChromaDB persistant (distance cosinus)."""
from __future__ import annotations

from pathlib import Path

import chromadb
import numpy as np
import pandas as pd
from chromadb.config import Settings

from shopagent.search.filters import SearchFilters

_BATCH = 1000


class VectorStore:
    """Une collection Chroma avec métadonnées `price` et `category` pour filtrer."""

    def __init__(self, path: Path, collection: str = "catalog") -> None:
        self.collection_name = collection
        self.client = chromadb.PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False)
        )

    def _collection(self):
        return self.client.get_collection(self.collection_name)

    def count(self) -> int:
        """Nombre de produits indexés (0 si la collection n'existe pas)."""
        try:
            return self._collection().count()
        except Exception:  # collection absente
            return 0

    def build(self, df: pd.DataFrame, embeddings: np.ndarray) -> None:
        """(Re)crée la collection à partir du catalogue et de ses vecteurs."""
        try:
            self.client.delete_collection(self.collection_name)
        except Exception:
            pass
        col = self.client.create_collection(self.collection_name, metadata={"hnsw:space": "cosine"})
        ids = df["product_id"].tolist()
        metas = [{"price": float(p), "category": c} for p, c in zip(df["price"], df["category"])]
        for i in range(0, len(ids), _BATCH):
            col.add(
                ids=ids[i : i + _BATCH],
                embeddings=embeddings[i : i + _BATCH].tolist(),
                metadatas=metas[i : i + _BATCH],
            )

    def search(
        self, query_vec: np.ndarray, n: int, filters: SearchFilters | None = None
    ) -> list[tuple[str, float]]:
        """Top n [(product_id, similarité cosinus)], filtres appliqués par Chroma."""
        where = filters.to_chroma_where() if filters else None
        res = self._collection().query(query_embeddings=[query_vec.tolist()], n_results=n, where=where)
        # Chroma renvoie une distance cosinus (0 = identique) ; similarité = 1 - distance
        return [(pid, 1.0 - dist) for pid, dist in zip(res["ids"][0], res["distances"][0])]
