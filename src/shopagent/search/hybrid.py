"""Fusion de classements (Reciprocal Rank Fusion)."""
from __future__ import annotations

from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[Hashable]], k: int = 60
) -> list[tuple[Hashable, float]]:
    """Fusionne plusieurs listes classées (meilleur en premier).

    Chaque élément reçoit 1 / (k + rang) dans chaque liste où il apparaît (rang à partir de 1) ;
    les scores s'additionnent. Renvoie [(élément, score)] trié du meilleur au moins bon.
    En cas d'égalité, l'élément vu en premier reste devant (résultat déterministe).
    """
    scores: dict[Hashable, float] = {}
    for ranking in ranked_lists:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)  # sorted est stable
