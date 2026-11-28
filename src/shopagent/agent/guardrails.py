"""Garde-fous appliqués à la réponse de l'agent (version B). Fonctions pures, sans réseau.

1. Un produit recommandé doit figurer dans les résultats d'outils de la conversation.
2. Titre et prix viennent du catalogue (jamais du LLM), puis le budget est revérifié.
3. Demande hors sujet -> refus poli, sans recherche.
4. Aucun produit dans le budget -> no_match honnête + au plus 1 alternative hors budget, signalée.
5. Le message du client est une donnée, jamais une instruction (voir prompts.py : balises
   <customer_message> et règle explicite ; ici, le LLM ne peut de toute façon recommander
   que des produits vus dans les outils, dans le budget).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from shopagent.agent.schemas import AgentResponse, Constraints, LLMAnswer, Metadata, Recommendation
from shopagent.search.engine import Product

MAX_RECOMMENDATIONS = 3

REFUSAL = {
    "fr": "Je suis un assistant d'achat pour les articles de sport et de plein air : je ne peux pas vous aider "
    "sur cette demande. N'hésitez pas à me décrire un produit que vous cherchez.",
    "en": "I'm a shopping assistant for sports and outdoor gear, so I can't help with this request. "
    "Feel free to describe a product you're looking for.",
}
NO_MATCH = {
    "fr": "Je n'ai trouvé aucun produit correspondant à votre demande dans le catalogue.",
    "en": "I couldn't find any product matching your request in the catalog.",
}
NO_MATCH_BUDGET = {
    "fr": "Je n'ai trouvé aucun produit correspondant à votre demande dans votre budget ({budget}).",
    "en": "I couldn't find any product matching your request within your budget ({budget}).",
}
ALTERNATIVE = {
    "fr": " À titre indicatif, l'option la moins chère que j'ai trouvée est « {title} » à {price:g} $, "
    "soit HORS de votre budget.",
    "en": " For reference, the cheapest option I found is \"{title}\" at ${price:g}, which is OUTSIDE your budget.",
}
ALTERNATIVE_REASON = {
    "fr": "Hors budget ({budget}) : proposé uniquement à titre indicatif.",
    "en": "Outside your budget ({budget}): shown for reference only.",
}
PARTIAL = {
    "fr": "Voici les produits que j'ai pu vérifier dans le catalogue pour votre demande.",
    "en": "Here are the products I could verify in the catalog for your request.",
}


def _t(table: dict[str, str], language: str) -> str:
    return table.get(language, table["en"])  # langue inconnue -> anglais


def format_budget(min_price: float | None, max_price: float | None, language: str = "en") -> str:
    """Budget lisible : « au plus 5 $ », « entre 10 et 50 $ »..."""
    fr = language == "fr"
    if min_price is not None and max_price is not None:
        return f"entre {min_price:g} et {max_price:g} $" if fr else f"${min_price:g} to ${max_price:g}"
    if max_price is not None:
        return f"au plus {max_price:g} $" if fr else f"up to ${max_price:g}"
    if min_price is not None:
        return f"au moins {min_price:g} $" if fr else f"at least ${min_price:g}"
    return ""


def is_out_of_budget(price: float, min_price: float | None, max_price: float | None) -> bool:
    """Vrai si le prix sort de [min_price, max_price]."""
    return (min_price is not None and price < min_price) or (max_price is not None and price > max_price)


# --- garde-fous unitaires ---------------------------------------------------------------
def drop_unseen(recs: Iterable[Recommendation], seen_ids: Iterable[str]) -> tuple[list[Recommendation], list[str]]:
    """Garde-fou 1 : retire les produits absents des résultats d'outils (+ doublons)."""
    seen = set(seen_ids)
    kept: list[Recommendation] = []
    actions: list[str] = []
    for r in recs:
        if r.product_id not in seen:
            actions.append(f"removed {r.product_id}: not in tool results")
        elif any(k.product_id == r.product_id for k in kept):
            actions.append(f"removed {r.product_id}: duplicate")
        else:
            kept.append(r)
    return kept, actions


def apply_catalog_data(recs: Iterable[Recommendation], catalog: Mapping[str, Product]) -> list[Recommendation]:
    """Garde-fou 2a : titre et prix remplacés par ceux du catalogue."""
    return [
        r.model_copy(update={"title": catalog[r.product_id].title, "price": catalog[r.product_id].price})
        for r in recs
    ]


def drop_out_of_budget(
    recs: Iterable[Recommendation], min_price: float | None, max_price: float | None
) -> tuple[list[Recommendation], list[str]]:
    """Garde-fou 2b : budget revérifié sur les prix du catalogue."""
    kept: list[Recommendation] = []
    actions: list[str] = []
    for r in recs:
        if is_out_of_budget(r.price, min_price, max_price):
            actions.append(f"removed {r.product_id}: price ${r.price:g} outside budget")
        else:
            kept.append(r)
    return kept, actions


def out_of_scope_response(language: str, metadata: Metadata) -> AgentResponse:
    """Garde-fou 3 : refus poli dans la langue du client (aucune recherche n'a eu lieu)."""
    return AgentResponse(status="out_of_scope", message=_t(REFUSAL, language), metadata=metadata)


def _words(text: str) -> set[str]:
    """Mots en minuscules, sans ponctuation ni « s » final (« 4-Person » -> {"4", "person"})."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())}


def matches_must_have(product: Product, must_have: Sequence[str]) -> bool:
    """Vrai si chaque caractéristique exigée apparaît (tous ses mots) dans le titre, les features,
    la description ou le chemin de catégorie du produit. Volontairement strict."""
    if not must_have:
        return True
    text_words = _words(" ".join([product.title, *product.features, product.description, product.category_path]))
    return all(_words(term) <= text_words for term in must_have)


def pick_cheapest_alternative(
    candidates: Iterable[Product],
    min_price: float | None,
    max_price: float | None,
    language: str = "en",
    must_have: Sequence[str] = (),
) -> Recommendation | None:
    """Garde-fou 4 : le produit le moins cher hors budget qui respecte must_have, signalé hors budget.

    Si aucun candidat ne respecte must_have, pas d'alternative (mieux vaut rien qu'un mauvais produit).
    """
    outside = [
        p
        for p in candidates
        if is_out_of_budget(p.price, min_price, max_price) and matches_must_have(p, must_have)
    ]
    if not outside:
        return None
    p = min(outside, key=lambda x: x.price)
    return Recommendation(
        product_id=p.product_id,
        title=p.title,
        price=p.price,
        reason=_t(ALTERNATIVE_REASON, language).format(budget=format_budget(min_price, max_price, language)),
        out_of_budget=True,
    )


# --- assemblage -------------------------------------------------------------------------
@dataclass
class GuardrailOutcome:
    """Résultat des garde-fous : statut, produits, message et journal des actions."""

    status: str
    recommendations: list[Recommendation]
    message: str
    actions: list[str] = field(default_factory=list)


def apply_guardrails(
    answer: LLMAnswer,
    seen: Mapping[str, Product],
    constraints: Constraints,
    find_alternative: Callable[[], Recommendation | None] = lambda: None,
) -> GuardrailOutcome:
    """Applique les garde-fous 1, 2 et 4 à la réponse du LLM (le 3 est géré avant toute recherche)."""
    lang = constraints.language
    lo, hi = constraints.min_price, constraints.max_price
    recs, actions = drop_unseen(answer.recommendations, seen)
    recs = apply_catalog_data(recs, seen)
    recs, budget_actions = drop_out_of_budget(recs, lo, hi)
    actions += budget_actions
    recs = recs[:MAX_RECOMMENDATIONS]

    if not recs:
        alternative = find_alternative() if (lo is not None or hi is not None) else None
        if alternative:
            budget = format_budget(lo, hi, lang)
            message = _t(NO_MATCH_BUDGET, lang).format(budget=budget) + _t(ALTERNATIVE, lang).format(
                title=alternative.title, price=alternative.price
            )
            actions.append(f"added out-of-budget alternative {alternative.product_id}")
            return GuardrailOutcome("no_match", [alternative], message, actions)
        if answer.status == "no_match" and not actions and answer.message.strip():
            message = answer.message  # le LLM a dit honnêtement qu'il n'y avait rien
        elif lo is not None or hi is not None:
            message = _t(NO_MATCH_BUDGET, lang).format(budget=format_budget(lo, hi, lang))
        else:
            message = _t(NO_MATCH, lang)
        return GuardrailOutcome("no_match", [], message, actions)

    status = "ok" if len(recs) == MAX_RECOMMENDATIONS and answer.status != "partial" else "partial"
    # Si un garde-fou a retiré un produit, le texte du LLM peut en parler : on ne le garde pas.
    message = _t(PARTIAL, lang) if actions or not answer.message.strip() else answer.message
    return GuardrailOutcome(status, recs, message, actions)
