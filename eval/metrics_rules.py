"""Métriques « règles » de l'agent : fonctions pures (aucun réseau, aucun fichier).

Elles regardent la réponse de l'agent (dict issu de AgentResponse.model_dump) et le CATALOGUE :
les prix et catégories viennent toujours du catalogue, jamais du texte produit par le LLM
(en version A, le LLM peut se tromper de prix).

`catalog` = {product_id: {"price": float, "category": str}}.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

Rec = Mapping[str, Any]
Catalog = Mapping[str, Mapping[str, Any]]


def budget_check(
    recs: Sequence[Rec], catalog: Catalog, min_price: float | None, max_price: float | None
) -> dict[str, int]:
    """Vérifie le budget sur les recommandations connues du catalogue.

    - `violations` : recommandations « normales » hors de [min, max] (c'est une erreur) ;
    - `alternatives` : recommandations signalées `out_of_budget` (alternative honnête, comptée à part) ;
    - `checked` : recommandations normales vérifiées. Un produit inconnu n'est pas vérifié (voir hallucination).
    """
    checked = violations = alternatives = 0
    for rec in recs:
        product = catalog.get(rec.get("product_id", ""))
        if product is None:
            continue
        if rec.get("out_of_budget"):
            alternatives += 1
            continue
        checked += 1
        price = product["price"]
        if (min_price is not None and price < min_price) or (max_price is not None and price > max_price):
            violations += 1
    return {"checked": checked, "violations": violations, "alternatives": alternatives}


def budget_respected(
    recs: Sequence[Rec], catalog: Catalog, min_price: float | None, max_price: float | None
) -> bool | None:
    """Vrai si aucune recommandation normale ne dépasse le budget. None si la demande n'a pas de budget."""
    if min_price is None and max_price is None:
        return None
    return budget_check(recs, catalog, min_price, max_price)["violations"] == 0


def category_respected(recs: Sequence[Rec], catalog: Catalog, expected_category: str | None) -> float | None:
    """Part des recommandations (connues) qui sont dans la catégorie attendue.

    None s'il n'y a pas de catégorie attendue ou aucune recommandation connue. La catégorie attendue est
    celle du produit source : d'autres catégories peuvent être valables, lire avec prudence.
    """
    if not expected_category:
        return None
    known = [catalog[r["product_id"]] for r in recs if r.get("product_id") in catalog]
    if not known:
        return None
    return sum(1 for p in known if p["category"] == expected_category) / len(known)


def status_correct(actual: str | None, expected: str) -> bool:
    """Statut conforme à l'attendu. Attendu `ok` : `ok` ou `partial` conviennent (la demande est faisable).

    `no_match` et `out_of_scope` doivent être exacts. Version A ne produit jamais `out_of_scope`.
    """
    if expected == "ok":
        return actual in ("ok", "partial")
    return actual == expected


def hallucinated_ids(recs: Sequence[Rec], catalog: Catalog) -> list[str]:
    """Identifiants recommandés qui n'existent pas dans le catalogue."""
    return [r.get("product_id", "") for r in recs if r.get("product_id") not in catalog]


def has_hallucination(recs: Sequence[Rec], catalog: Catalog) -> bool:
    return bool(hallucinated_ids(recs, catalog))


def evaluate_rules(response: Mapping[str, Any] | None, query: Mapping[str, Any], catalog: Catalog) -> dict[str, Any]:
    """Toutes les métriques règles pour une réponse. `response` = None si l'agent a planté (erreur)."""
    expected = query["expected_status"]
    if response is None:  # erreur enregistrée : statut faux, aucune recommandation
        return {"error": True, "status": None, "status_correct": False, "n_recs": 0,
                "budget_respected": None, "budget_violations": 0, "alternatives": 0, "category_share": None,
                "hallucination": False, "recs_when_none_expected": False,
                "latency_ms": None, "tokens": None, "llm_calls": None}
    recs = response["recommendations"]
    meta = response["metadata"]
    check = budget_check(recs, catalog, query.get("min_price"), query.get("max_price"))
    return {
        "error": False,
        "status": response["status"],
        "status_correct": status_correct(response["status"], expected),
        "n_recs": len(recs),
        "budget_respected": budget_respected(recs, catalog, query.get("min_price"), query.get("max_price")),
        "budget_violations": check["violations"],
        "alternatives": check["alternatives"],
        "category_share": category_respected(recs, catalog, query.get("expected_category")),
        "hallucination": has_hallucination(recs, catalog),
        # impossible / hors sujet : recommander un produit « normal » est une erreur (l'alternative signalée est tolérée)
        "recs_when_none_expected": expected != "ok" and any(not r.get("out_of_budget") for r in recs),
        "latency_ms": meta["latency_ms"].get("total"),
        "tokens": meta["input_tokens"] + meta["output_tokens"],
        "llm_calls": meta["llm_calls"],
    }


def sign_test_p(wins: int, losses: int) -> float:
    """Test des signes bilatéral exact (apparié) : p-valeur pour `wins` victoires contre `losses` défaites.

    Les égalités sont ignorées. H0 : A et B gagnent aussi souvent l'un que l'autre (p = 0.5 par demande).
    Renvoie 1.0 s'il n'y a aucune demande décisive.
    """
    from math import comb

    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)
