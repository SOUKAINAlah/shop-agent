"""Extraction des contraintes d'une demande client avec un LLM (rôle « extraction »)."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import get_args

import pandas as pd
from pydantic import ValidationError

from shopagent.agent.prompts import EXTRACTION_RETRY, EXTRACTION_SYSTEM
from shopagent.agent.schemas import Category, Constraints
from shopagent.config import ROOT, load_config
from shopagent.llm.base import LLMClient, LLMResponse
from shopagent.llm.factory import get_llm


class ExtractionError(RuntimeError):
    """Le modèle n'a pas produit de JSON valide, même après une nouvelle tentative."""


@lru_cache(maxsize=1)
def load_categories() -> tuple[str, ...]:
    """Catégories du catalogue (lues dans le parquet) ; à défaut, celles du schéma."""
    path = ROOT / load_config()["paths"]["processed"] / "catalog.parquet"
    try:
        return tuple(sorted(pd.read_parquet(path, columns=["category"])["category"].unique()))
    except (OSError, KeyError):
        return tuple(get_args(Category))


def resolve_price_preference(c: Constraints, df: pd.DataFrame) -> tuple[Constraints, str | None]:
    """Si le client veut « pas cher » sans budget, fixe max_price = prix médian de la catégorie.

    La médiane est calculée sur le catalogue (médiane globale si pas de catégorie).
    Renvoie les contraintes (copie) et une note à montrer au client, ou None si rien n'a changé.
    """
    if c.price_preference != "low" or c.max_price is not None:
        return c, None
    in_category = df.loc[df["category"] == c.category, "price"] if c.category else df["price"]
    median = round(float((in_category if len(in_category) else df["price"]).median()), 2)
    if c.min_price is not None and median < c.min_price:
        return c, None  # médiane incompatible avec le minimum demandé : on ne touche à rien
    where = f"category {c.category}" if c.category and len(in_category) else "the whole catalog"
    if c.language == "fr":
        where_fr = f"la catégorie {c.category}" if c.category and len(in_category) else "tout le catalogue"
        note = f"Pas de budget indiqué : prix maximum fixé à {median:g} $, le prix médian de {where_fr}."
    else:
        note = f"No budget given: max price set to ${median:g}, the median price of {where}."
    return c.model_copy(update={"max_price": median}), note


def _parse(raw: str) -> Constraints:
    """JSON -> Constraints ; lève ValueError ou ValidationError si invalide."""
    start, end = raw.find("{"), raw.rfind("}")  # tolère du texte ou des ``` autour de l'objet JSON
    if start < 0 or end < start:
        raise ValueError("no JSON object found")
    return Constraints.model_validate(json.loads(raw[start : end + 1]))


def extract_with_usage(message: str, llm: LLMClient | None = None) -> tuple[Constraints, list[LLMResponse]]:
    """Comme extract_constraints(), mais renvoie aussi les réponses LLM (tokens, latence, cache)."""
    llm = llm or get_llm("extraction")
    system = EXTRACTION_SYSTEM.format(categories="\n".join(f"- {c}" for c in load_categories()))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": message}]

    responses: list[LLMResponse] = []
    try:
        response = llm.chat(messages, json_mode=True, temperature=0)
    except Exception as error:
        if getattr(error, "status_code", None) != 400:
            raise
        # Groq/gpt-oss : « Failed to generate JSON » (surtout sur des messages qui sont des ordres).
        # Une seule relance en mode libre ; _parse() sait retrouver l'objet JSON dans le texte.
        response = llm.chat(messages, json_mode=False, temperature=0)
        responses.append(response)
        if "{" not in response.text:
            # le modèle a refusé en texte libre (ex. « I can't comply » devant une injection) : demande hors sujet
            refusal = Constraints(query_en="", in_scope=False, notes="extractor refused in plain text (no JSON)")
            return refusal, responses
    else:
        responses.append(response)
    try:
        return _parse(response.text), responses
    except (ValueError, ValidationError) as first_error:
        # 1 seule nouvelle tentative : on montre au modèle sa réponse et l'erreur
        messages += [
            {"role": "assistant", "content": response.text},
            {"role": "user", "content": EXTRACTION_RETRY.format(error=str(first_error)[:800])},
        ]
        retry = llm.chat(messages, json_mode=True, temperature=0)
        responses.append(retry)
        try:
            return _parse(retry.text), responses
        except (ValueError, ValidationError) as second_error:
            raise ExtractionError(f"réponse invalide après 2 essais: {str(second_error)[:300]}") from second_error


def extract_constraints(message: str, llm: LLMClient | None = None) -> Constraints:
    """Extrait les contraintes (prix, catégorie, requête anglaise...) d'un message client."""
    return extract_with_usage(message, llm)[0]
