"""Outils partagés par les scripts d'évaluation : appels LLM espacés, lecture des demandes, recherche par config."""
from __future__ import annotations

import json
import time
from pathlib import Path
from collections.abc import Callable
from typing import Any, TypeVar

from shopagent.llm.base import LLMClient, LLMResponse, is_retryable, retry_after_seconds

EVAL_DIR = Path(__file__).resolve().parent
QUERIES_PATH = EVAL_DIR / "queries.jsonl"
RELEVANCE_PATH = EVAL_DIR / "relevance.jsonl"
REPORTS = EVAL_DIR / "reports"

T = TypeVar("T")
_last_call = 0.0


def chat_paced(llm: LLMClient, messages: list[dict[str, Any]], min_interval: float, **kwargs: Any) -> LLMResponse:
    """llm.chat() en gardant au moins `min_interval` s entre deux vrais appels réseau.

    Les réponses lues dans le cache disque ne comptent pas (aucun appel, aucune attente).
    Sert à rester sous la limite « requêtes par minute » du palier gratuit.
    """
    global _last_call
    wait = _last_call + min_interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    response = llm.chat(messages, **kwargs)
    if not response.cached:
        _last_call = time.monotonic()
    return response


class QuotaExhausted(RuntimeError):
    """Quota journalier épuisé (429 « per day » ou Retry-After très long) : inutile d'attendre, on s'arrête."""


DAILY_RETRY_AFTER = 900.0  # un Retry-After plus long (s) est traité comme un quota journalier


def patiently(fn: Callable[[], T], what: str, max_wait: float = 1200.0, retry_429: bool = False) -> T:
    """Exécute fn() ; une erreur réseau/serveur (timeout, coupure, 5xx) est retentée avec backoff
    (5 s, 10 s, ... plafonné à 60 s) pendant `max_wait` s au plus. Jamais sautée : si le délai est
    dépassé, l'erreur est relevée et le script s'arrête (reprise possible ensuite).

    429 : relevé tout de suite si `retry_429` est faux. Sinon retenté en respectant Retry-After,
    sauf quota journalier -> QuotaExhausted.
    """
    waited, delay = 0.0, 5.0
    while True:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if not is_retryable(e) or waited >= max_wait:
                raise
            pause = delay
            if getattr(e, "status_code", None) == 429:
                if not retry_429:
                    raise
                hint = retry_after_seconds(e)
                # quota journalier : seulement si le délai annoncé est très long (ou absent). Un « per day »
                # avec un Retry-After court est une recharge progressive (Groq) : on attend.
                if hint > DAILY_RETRY_AFTER or ("per day" in str(e).lower() and hint == 0):
                    raise QuotaExhausted(f"quota journalier épuisé (Retry-After {hint:.0f}s)") from e
                pause = max(delay, min(hint + 1, 120.0))
            print(f"  {what}: {type(e).__name__}, nouvel essai dans {pause:.0f}s (attendu {waited:.0f}s)", flush=True)
            time.sleep(pause)
            waited += pause
            delay = min(delay * 2, 60.0)


def load_queries(path: Path = QUERIES_PATH) -> list[dict[str, Any]]:
    """Lit queries.jsonl (une demande JSON par ligne)."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --- les 4 configurations de recherche comparées ------------------------------------------
CONFIGS = ("A", "A+extraction", "B", "B sans rerank")
TOP_K = 10


def get_filters_and_query(raw_query: str, engine: Any) -> tuple[str, Any, str | None]:
    """Extraction (LLM `extraction`, cache disque) -> (query_en, SearchFilters, erreur éventuelle).

    Mêmes règles que l'agent : « pas cher » sans budget -> prix médian de la catégorie.
    Si l'extraction échoue ou juge la demande hors sujet, on retombe sur la requête brute sans filtre.
    """
    from shopagent.agent.constraints import ExtractionError, extract_constraints, resolve_price_preference
    from shopagent.search.filters import SearchFilters

    try:
        c = extract_constraints(raw_query)
    except ExtractionError as e:
        return raw_query, SearchFilters(), f"extraction_error: {e}"
    if not c.in_scope:
        return raw_query, SearchFilters(), "extraction: in_scope=false"
    c, _ = resolve_price_preference(c, engine.df)
    return c.query_en, SearchFilters(min_price=c.min_price, max_price=c.max_price, category=c.category), None


def rank_all(engine: Any, raw_query: str) -> tuple[dict[str, list[Any]], dict[str, Any]]:
    """Top-10 de chaque configuration pour une demande, + infos d'extraction (pour le rapport)."""
    from shopagent.search.filters import SearchFilters

    query_en, filters, error = get_filters_and_query(raw_query, engine)
    runs = {
        "A": engine.search(raw_query, SearchFilters(), mode="A", k=TOP_K),
        "A+extraction": engine.search(query_en, filters, mode="A", k=TOP_K),
        "B": engine.search(query_en, filters, mode="B", k=TOP_K),
        "B sans rerank": engine.search(query_en, filters, mode="B", k=TOP_K, rerank=False),
    }
    info = {"query_en": query_en, "filters": filters.model_dump(exclude_none=True), "error": error}
    return runs, info


def stratified_subset(queries: list[dict[str, Any]], n: int, seed: int = 42) -> list[str]:
    """Identifiants de `n` demandes, mêmes proportions par type que `queries` (graine fixe).

    Répartition par la méthode du plus grand reste ; les égalités sont tranchées par la graine.
    Dans chaque type, les demandes sont tirées au hasard (graine fixe). Renvoie les ids dans l'ordre du fichier.
    """
    import random

    rng = random.Random(seed)
    by_type: dict[str, list[str]] = {}
    for q in queries:
        by_type.setdefault(q["type"], []).append(q["id"])
    exact = {t: n * len(ids) / len(queries) for t, ids in by_type.items()}
    alloc = {t: int(v) for t, v in exact.items()}
    ties = sorted(exact, key=lambda t: (exact[t] - alloc[t], rng.random()), reverse=True)
    for t in ties[: n - sum(alloc.values())]:
        alloc[t] += 1
    chosen = {i for t, ids in by_type.items() for i in rng.sample(ids, alloc[t])}
    return [q["id"] for q in queries if q["id"] in chosen]
