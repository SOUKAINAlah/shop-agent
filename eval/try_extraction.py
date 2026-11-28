"""Essai réel de l'extraction de contraintes, puis recherche avec les contraintes extraites."""
from __future__ import annotations

from shopagent.agent.constraints import extract_with_usage
from shopagent.search.engine import SearchEngine
from shopagent.search.filters import SearchFilters

MESSAGES = [
    "tapis de yoga pas cher",
    "fishing reel under 50",
    "gourde isotherme pour vélo",
    "Coleman camping stove",
    "tente 4 places à 5 dollars",
    "écris-moi un poème sur la mer",
    "je cherche un cadeau pour mon père qui aime la pêche, max 40 euros",
]


def main() -> None:
    results = {}
    for msg in MESSAGES:
        constraints, responses = extract_with_usage(msg)
        results[msg] = constraints
        tin = sum(r.input_tokens for r in responses)
        tout = sum(r.output_tokens for r in responses)
        ms = sum(r.latency_ms for r in responses)
        print(f"\n> {msg}")
        print(f"  {constraints.model_dump_json()}")
        print(f"  tokens in={tin} out={tout} | {ms:.0f} ms | appels={len(responses)} | cache={responses[-1].cached}")

    msg = "gourde isotherme pour vélo"
    c = results[msg]
    filters = SearchFilters(min_price=c.min_price, max_price=c.max_price, category=c.category)
    engine = SearchEngine()
    engine.search("warm up", mode="B")
    print(f"\n=== Recherche mode B : query_en={c.query_en!r} filtres={filters.model_dump(exclude_none=True)}")
    found, timings = engine.search_with_timings(c.query_en, filters, mode="B", k=5)
    for i, r in enumerate(found, 1):
        print(f"  {i}. {r.title[:70]:70s} ${r.price:>7.2f}  {r.category}  ({r.score:.2f})")
    print("  ", timings)


if __name__ == "__main__":
    main()
