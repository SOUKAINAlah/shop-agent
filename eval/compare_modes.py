"""Compare le mode A (vectoriel) et le mode B (hybride + reranking) sur quelques requêtes."""
from __future__ import annotations

from shopagent.search.engine import SearchEngine
from shopagent.search.filters import SearchFilters

QUERIES = [
    ("lightweight tent for backpacking", None),
    ("tapis de yoga pas cher", None),
    ("fishing reel under 50", None),
    ("gourde isotherme pour vélo", None),
    ("Coleman camping stove", None),
]


def show(label: str, results, timings: dict[str, float]) -> None:
    print(f"  [{label}] " + "  ".join(f"{k}={v}ms" for k, v in timings.items()))
    for i, r in enumerate(results[:5], 1):
        print(f"     {i}. {r.title[:70]:70s} ${r.price:>7.2f}  {r.category}  ({r.score:.3f})")


def main() -> None:
    engine = SearchEngine()
    # Échauffement : le 1er appel charge les modèles, on ne veut pas le compter dans les latences
    engine.search("warm up", mode="B")
    for query, filters in QUERIES:
        print(f"\n=== {query!r}")
        for mode in ("A", "B"):
            results, timings = engine.search_with_timings(query, filters, mode=mode, k=5)
            show(mode, results, timings)


if __name__ == "__main__":
    main()
