"""Outils du LLM (search_products, get_product_details) et leur exécution via SearchEngine.

Le budget de la demande est imposé ICI, dans le code : le LLM peut resserrer le budget mais
jamais l'élargir. La catégorie, elle, est une contrainte souple (relancée sans catégorie
si moins de 3 résultats).
"""
from __future__ import annotations

import json
from typing import Any, get_args

from pydantic import ValidationError

from shopagent.agent.schemas import Category, Constraints
from shopagent.search.engine import Product, SearchEngine
from shopagent.search.filters import SearchFilters

MIN_RESULTS_FOR_CATEGORY = 3
MAX_K = 20
DEFAULT_K = 6  # 6 candidats suffisent pour en recommander 3 (et coûtent 40 % de tokens en moins)
CATEGORIES = tuple(get_args(Category))

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Search the catalog (English keywords). Returns compact product cards (prices in USD).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "min_price": {"type": "number"},
                    "max_price": {"type": "number"},
                    "category": {"type": "string", "enum": list(CATEGORIES)},
                    "k": {"type": "integer", "description": "default 6, max 20"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_details",
            "description": "Full details (all features, description) of one product.",
            "parameters": {
                "type": "object",
                "properties": {"product_id": {"type": "string"}},
                "required": ["product_id"],
            },
        },
    },
]


def compact_product(p: Product) -> dict[str, Any]:
    """Fiche courte pour le LLM : id, titre, prix, catégorie, note, nb d'avis, 2 features."""
    return {
        "product_id": p.product_id,
        "title": p.title[:90],
        "price": p.price,
        "category": p.category,
        "rating": p.average_rating,
        "n_ratings": p.rating_number,
        "features": [f[:80] for f in p.features[:2]],
    }


def to_json(data: object) -> str:
    """JSON compact (sans espaces) : moins de tokens."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _number(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


class ToolExecutor:
    """Exécute les appels d'outils d'une conversation et mémorise les produits vus (`seen`)."""

    def __init__(self, engine: SearchEngine, constraints: Constraints | None = None, mode: str = "B") -> None:
        self.engine = engine
        self.constraints = constraints
        self.mode = mode
        self.seen: dict[str, Product] = {}  # garde-fou 1 : seuls ces produits peuvent être recommandés
        self.relaxations: list[str] = []
        self.category_dropped = False
        self.search_ms = 0.0
        self.n_calls = 0

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        """Exécute un outil et renvoie le résultat en texte JSON (message de rôle « tool »)."""
        self.n_calls += 1
        if "_raw" in arguments:
            result: dict[str, Any] = {"error": "tool arguments were not valid JSON"}
        elif name == "search_products":
            result = self._search(arguments)
        elif name == "get_product_details":
            result = self._details(arguments)
        else:
            result = {"error": f"unknown tool: {name}"}
        return to_json(result)

    def _effective_filters(self, args: dict[str, Any]) -> SearchFilters:
        """Filtres du LLM + budget de la demande : le budget ne peut qu'être resserré."""
        c = self.constraints
        lows = [v for v in (_number(args.get("min_price")), c.min_price if c else None) if v is not None]
        highs = [v for v in (_number(args.get("max_price")), c.max_price if c else None) if v is not None]
        category = args.get("category") or (c.category if c else None)
        return SearchFilters(
            min_price=max(lows) if lows else None,
            max_price=min(highs) if highs else None,
            category=category,
        )

    def _search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            return {"error": "query is required"}
        if args.get("category") and args["category"] not in CATEGORIES:
            return {"error": f"unknown category {args['category']!r}", "valid_categories": list(CATEGORIES)}
        try:
            filters = self._effective_filters(args)
        except ValidationError:
            return {"error": "min_price is greater than max_price: no product can match"}
        k = max(1, min(int(_number(args.get("k")) or DEFAULT_K), MAX_K))

        results, timings = self.engine.search_with_timings(query, filters, mode=self.mode, k=k)
        self.search_ms += timings.get("total", 0.0)
        note = None
        if filters.category and len(results) < MIN_RESULTS_FOR_CATEGORY:
            # contrainte souple : on relance sans la catégorie (le budget, lui, est conservé)
            self.category_dropped = True
            if self.constraints and self.constraints.language == "fr":
                note = f"Catégorie « {filters.category} » retirée : seulement {len(results)} résultat(s) avec elle"
            else:
                note = f"category '{filters.category}' dropped: only {len(results)} result(s) with it"
            if note not in self.relaxations:
                self.relaxations.append(note)
            filters = filters.model_copy(update={"category": None})
            results, timings = self.engine.search_with_timings(query, filters, mode=self.mode, k=k)
            self.search_ms += timings.get("total", 0.0)

        cards = []
        for r in results:
            product = self.engine.get_product(r.product_id)
            if product is not None:
                self.seen[product.product_id] = product
                cards.append(compact_product(product))
        out: dict[str, Any] = {
            "count": len(cards),
            "applied_filters": filters.model_dump(exclude_none=True),
            "results": cards,
        }
        if note:
            out["note"] = note
        return out

    def _details(self, args: dict[str, Any]) -> dict[str, Any]:
        product = self.engine.get_product(str(args.get("product_id") or ""))
        if product is None:
            return {"error": "unknown product_id"}
        self.seen[product.product_id] = product
        card = compact_product(product)
        card.update(
            features=[f[:200] for f in product.features],
            description=product.description[:500],
            store=product.store,
        )
        return card
