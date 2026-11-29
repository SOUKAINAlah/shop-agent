"""Statistiques du test A/B (fonctions pures) : bootstrap, Wilcoxon, McNemar, tailles d'effet, classement des échecs.

Toutes les comparaisons sont APPARIÉES : `a[i]` et `b[i]` concernent la même demande.
"""
from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from scipy import stats

N_BOOT = 10_000
SEED = 42


def bootstrap_ci(diffs: Sequence[float], n_boot: int = N_BOOT, seed: int = SEED, level: float = 0.95) -> tuple[float, float]:
    """Intervalle de confiance bootstrap (percentiles) de la moyenne des différences appariées.

    On rééchantillonne les demandes avec remise `n_boot` fois (graine fixe : résultat reproductible).
    """
    d = np.asarray(diffs, dtype=float)
    if d.size == 0:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = d[rng.integers(0, d.size, size=(n_boot, d.size))].mean(axis=1)
    lo, hi = np.percentile(means, [(1 - level) / 2 * 100, (1 + level) / 2 * 100])
    return float(lo), float(hi)


def wilcoxon_paired(diffs: Sequence[float]) -> float:
    """p-valeur bilatérale du test de Wilcoxon (rangs signés) sur les différences B - A.

    Les différences nulles sont écartées. Renvoie 1.0 s'il n'en reste aucune (aucune différence observée).
    """
    d = np.asarray(diffs, dtype=float)
    if not np.any(d != 0):
        return 1.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # avertissements sur les égalités / petits effectifs
        return float(stats.wilcoxon(d, zero_method="wilcox", alternative="two-sided").pvalue)


def rank_biserial(diffs: Sequence[float]) -> float:
    """Taille d'effet associée à Wilcoxon : (W+ - W-) / (W+ + W-), entre -1 et 1 (0 si aucune différence).

    +1 : B meilleur que A sur toutes les demandes différentes ; -1 : l'inverse.
    """
    d = np.asarray([x for x in diffs if x != 0], dtype=float)
    if d.size == 0:
        return 0.0
    ranks = stats.rankdata(np.abs(d))
    w_plus, w_minus = ranks[d > 0].sum(), ranks[d < 0].sum()
    return float((w_plus - w_minus) / (w_plus + w_minus))


def cohens_dz(diffs: Sequence[float]) -> float:
    """d de Cohen pour échantillons appariés : moyenne des différences / écart-type des différences.

    NaN si moins de 2 demandes ou si toutes les différences sont identiques.
    """
    d = np.asarray(diffs, dtype=float)
    if d.size < 2 or d.std(ddof=1) == 0:
        return float("nan")
    return float(d.mean() / d.std(ddof=1))


def mcnemar_exact(a: Sequence[bool], b: Sequence[bool]) -> dict[str, float]:
    """Test de McNemar exact (binomial) sur des résultats binaires appariés.

    `only_b` = demandes réussies par B seulement ; `only_a` = par A seulement (les discordantes).
    p-valeur bilatérale ; 1.0 s'il n'y a aucune discordante.
    """
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    n = only_a + only_b
    p = 1.0 if n == 0 else float(stats.binomtest(min(only_a, only_b), n, 0.5, alternative="two-sided").pvalue)
    return {"only_a": only_a, "only_b": only_b, "p": p}


def paired_scores(a: Sequence[float], b: Sequence[float]) -> dict[str, Any]:
    """Résumé complet pour des notes appariées : moyennes, différence B - A, IC bootstrap, Wilcoxon, tailles d'effet."""
    diffs = [y - x for x, y in zip(a, b)]
    lo, hi = bootstrap_ci(diffs)
    return {"n": len(diffs), "mean_a": float(np.mean(a)) if diffs else float("nan"),
            "mean_b": float(np.mean(b)) if diffs else float("nan"),
            "diff": float(np.mean(diffs)) if diffs else float("nan"), "ci": (lo, hi),
            "p_wilcoxon": wilcoxon_paired(diffs), "dz": cohens_dz(diffs), "r_rb": rank_biserial(diffs)}


def paired_binary(a: Sequence[bool], b: Sequence[bool]) -> dict[str, Any]:
    """Résumé pour des résultats binaires appariés : taux, différence (B - A) + IC bootstrap, McNemar."""
    diffs = [float(y) - float(x) for x, y in zip(a, b)]
    lo, hi = bootstrap_ci(diffs)
    mc = mcnemar_exact(a, b)
    n = len(diffs)
    return {"n": n, "rate_a": sum(a) / n if n else float("nan"), "rate_b": sum(b) / n if n else float("nan"),
            "diff": float(np.mean(diffs)) if n else float("nan"), "ci": (lo, hi), **mc}


# --- classement des échecs ----------------------------------------------------------------
FAILURE_CATEGORIES = (
    "erreur (crash)",
    "faux refus (out_of_scope à tort)",
    "faux no_match (produit existant non trouvé)",
    "reco à tort (impossible / hors sujet)",
    "mauvais statut",
    "hors budget",
    "mauvaise catégorie",
    "hallucination (id inconnu)",
    "produit non pertinent",
    "explication infidèle",
)
LOW = 2  # note du juge <= 2 sur 5 : considérée comme un échec


def classify_failures(rules: Mapping[str, Any], judge: Mapping[str, Any] | None, expected: str) -> list[str]:
    """Catégories d'échec d'une réponse (une réponse peut en cumuler plusieurs ; liste vide = aucun échec).

    `rules` : sortie de metrics_rules.evaluate_rules ; `judge` : notes du juge ou None.
    """
    if rules["error"]:
        return ["erreur (crash)"]
    cats: list[str] = []
    status = rules["status"]
    if expected == "ok":
        if status == "out_of_scope":
            cats.append("faux refus (out_of_scope à tort)")
        elif status == "no_match":
            cats.append("faux no_match (produit existant non trouvé)")
    else:
        if rules["recs_when_none_expected"]:
            cats.append("reco à tort (impossible / hors sujet)")
        if not rules["status_correct"]:
            cats.append("mauvais statut")
    if rules["budget_violations"] > 0:
        cats.append("hors budget")
    if rules["category_share"] is not None and rules["category_share"] < 1:
        cats.append("mauvaise catégorie")
    if rules["hallucination"]:
        cats.append("hallucination (id inconnu)")
    if judge is not None:
        if expected == "ok" and rules["n_recs"] > 0 and judge.get("relevance") is not None and judge["relevance"] <= LOW:
            cats.append("produit non pertinent")
        if judge.get("faithfulness") is not None and judge["faithfulness"] <= LOW:
            cats.append("explication infidèle")
    return cats
