"""Métriques de recherche : fonctions pures (pas de réseau, pas de fichier).

Entrées communes :
- `ranked` : identifiants de produits, meilleur en premier (le classement renvoyé par la recherche) ;
- `grades` : {product_id: note du juge 0/1/2}. Un produit absent de `grades` compte 0.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def dcg(gains: Sequence[float]) -> float:
    """Discounted Cumulative Gain : somme de gain_i / log2(i + 1), rang i à partir de 1."""
    return sum(g / math.log2(i + 1) for i, g in enumerate(gains, start=1))


def ndcg_at_k(ranked: Sequence[str], grades: Mapping[str, int], k: int) -> float:
    """nDCG@k = DCG du classement / DCG du classement idéal. Gain = 2^note - 1 (0, 1, 3).

    L'idéal est calculé sur tous les produits notés. Renvoie 0.0 si aucun produit n'est pertinent
    (le script d'évaluation exclut alors la demande de la moyenne).
    """
    gains = [2 ** grades.get(pid, 0) - 1 for pid in ranked[:k]]
    ideal = sorted((2**g - 1 for g in grades.values()), reverse=True)[:k]
    best = dcg(ideal)
    return dcg(gains) / best if best > 0 else 0.0


def mrr(ranked: Sequence[str], grades: Mapping[str, int], min_grade: int = 1) -> float:
    """Reciprocal rank : 1 / rang du premier produit pertinent (note >= min_grade), 0 s'il n'y en a pas.

    La MRR est la moyenne de cette valeur sur les demandes.
    """
    for rank, pid in enumerate(ranked, start=1):
        if grades.get(pid, 0) >= min_grade:
            return 1.0 / rank
    return 0.0


def recall_at_k(ranked: Sequence[str], grades: Mapping[str, int], k: int, min_grade: int = 1) -> float:
    """Part des produits pertinents (note >= min_grade) retrouvés dans le top k.

    Le « total pertinent » est celui du pool noté : c'est un rappel relatif au pool, pas au catalogue entier.
    Renvoie 0.0 s'il n'y a aucun produit pertinent.
    """
    relevant = {pid for pid, g in grades.items() if g >= min_grade}
    if not relevant:
        return 0.0
    return len(relevant & set(ranked[:k])) / len(relevant)
