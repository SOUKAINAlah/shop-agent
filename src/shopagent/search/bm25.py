"""Recherche lexicale BM25 construite en mémoire."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

from shopagent.search.filters import SearchFilters

STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were will with "
    "i me my we you your he she they them their not no but if so than then there these those can do does "
    "up down out over under about into".split()
)
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)  # suites de lettres/chiffres : la ponctuation saute


def tokenize(text: str) -> list[str]:
    """Minuscules, sans ponctuation, sans stopwords anglais."""
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


class BM25Index:
    """BM25Okapi sur la colonne `search_text` du catalogue."""

    def __init__(self, df: pd.DataFrame) -> None:
        self.df = df.reset_index(drop=True)
        self.bm25 = BM25Okapi([tokenize(t) for t in self.df["search_text"]])

    def search(
        self, query: str, n: int, filters: SearchFilters | None = None
    ) -> list[tuple[str, float]]:
        """Top n [(product_id, score BM25)] ; les produits filtrés sont exclus avant le classement."""
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens).astype(float)
        if filters and not filters.is_empty():
            scores[~filters.mask(self.df)] = -np.inf
        top = np.argsort(-scores, kind="stable")[:n]
        ids = self.df["product_id"].to_numpy()
        return [(ids[i], float(scores[i])) for i in top if scores[i] > 0]
