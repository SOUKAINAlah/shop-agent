"""Filtres de recherche (prix, catégorie), partagés par le vectoriel et BM25."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, model_validator


class SearchFilters(BaseModel):
    """Filtres optionnels : prix minimum, prix maximum, catégorie exacte."""

    min_price: float | None = None
    max_price: float | None = None
    category: str | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> "SearchFilters":
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price doit être <= max_price")
        return self

    def is_empty(self) -> bool:
        """Vrai si aucun filtre n'est défini."""
        return self.min_price is None and self.max_price is None and not self.category

    def to_chroma_where(self) -> dict[str, Any] | None:
        """Clause `where` de ChromaDB (None si aucun filtre)."""
        clauses: list[dict[str, Any]] = []
        if self.min_price is not None:
            clauses.append({"price": {"$gte": self.min_price}})
        if self.max_price is not None:
            clauses.append({"price": {"$lte": self.max_price}})
        if self.category:
            clauses.append({"category": {"$eq": self.category}})
        if not clauses:
            return None
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}

    def mask(self, df: pd.DataFrame) -> np.ndarray:
        """Masque booléen (une valeur par ligne) des produits qui respectent les filtres."""
        keep = np.ones(len(df), dtype=bool)
        if self.min_price is not None:
            keep &= (df["price"] >= self.min_price).to_numpy()
        if self.max_price is not None:
            keep &= (df["price"] <= self.max_price).to_numpy()
        if self.category:
            keep &= (df["category"] == self.category).to_numpy()
        return keep
