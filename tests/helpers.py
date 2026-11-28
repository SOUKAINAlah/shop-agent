"""Faux moteur de recherche et faux LLM pour tester l'agent sans réseau."""
from __future__ import annotations

import json

import pandas as pd

from shopagent.llm.base import LLMClient, LLMResponse, ToolCall
from shopagent.search.engine import Product, SearchResult


def make_product(pid: str, price: float, category: str, title: str | None = None) -> Product:
    return Product(
        product_id=pid,
        title=title or f"Product {pid}",
        price=price,
        average_rating=4.5,
        rating_number=100,
        store="Store",
        category=category,
        category_path=f"Sports & Outdoors > Sports > {category}",
        features=["feature one", "feature two", "feature three", "feature four"],
        description="A description.",
        image_url=None,
    )


CATALOG = [
    make_product("y1", 10, "Yoga", "Budget Yoga Mat"),
    make_product("y2", 20, "Yoga", "Standard Yoga Mat"),
    make_product("y3", 60, "Yoga", "Premium Yoga Mat"),
    make_product("t1", 100, "Camping & Hiking", "4-Person Tent"),
    make_product("t2", 150, "Camping & Hiking", "Family Tent"),
    make_product("f1", 15, "Fishing", "Fishing Reel A"),
    make_product("f2", 30, "Fishing", "Fishing Reel B"),
    make_product("f3", 45, "Fishing", "Fishing Reel C"),
    make_product("f4", 90, "Fishing", "Fishing Reel D"),
]


class FakeEngine:
    """Imite SearchEngine : applique seulement les filtres de prix et de catégorie."""

    def __init__(self, products: list[Product] | None = None) -> None:
        self.products = {p.product_id: p for p in (products or CATALOG)}
        self.df = pd.DataFrame([{"category": p.category, "price": p.price} for p in self.products.values()])
        self.calls: list[tuple] = []  # (query, filters, mode, k)

    def search_with_timings(self, query, filters=None, mode="B", k=10):
        self.calls.append((query, filters, mode, k))
        found = [
            p
            for p in self.products.values()
            if (filters is None or filters.mask(pd.DataFrame([{"price": p.price, "category": p.category}]))[0])
        ][:k]
        results = [
            SearchResult(product_id=p.product_id, title=p.title, price=p.price, category=p.category, rating=4.5, score=1.0)
            for p in found
        ]
        return results, {"total": 1.0}

    def search(self, *args, **kwargs):
        return self.search_with_timings(*args, **kwargs)[0]

    def get_product(self, product_id):
        return self.products.get(product_id)


class FakeHTTPError(Exception):
    """Erreur HTTP simulée (status_code comme dans les SDK openai/anthropic)."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ScriptedLLM(LLMClient):
    """Renvoie des réponses préparées, dans l'ordre ; garde chaque appel (messages, outils, json_mode)."""

    def __init__(self, replies: list[LLMResponse | str | Exception]) -> None:
        super().__init__("scripted")
        self.replies = list(replies)
        self.calls: list[dict] = []

    def _complete(self, messages, tools, json_mode, temperature):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools, "json_mode": json_mode})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, LLMResponse) else LLMResponse(text=reply, input_tokens=100, output_tokens=20)


def tool_call(name: str = "search_products", call_id: str = "c1", **arguments) -> LLMResponse:
    return LLMResponse(tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)], input_tokens=100, output_tokens=10)


def extraction(**fields) -> str:
    """JSON d'extraction de contraintes avec des valeurs par défaut."""
    base = {"query_en": "yoga mat", "language": "en", "in_scope": True}
    return json.dumps({**base, **fields})


def answer(status: str = "ok", message: str = "Here you go.", **recs) -> str:
    """JSON de réponse finale ; recs = {product_id: prix annoncé par le LLM}."""
    return json.dumps(
        {
            "status": status,
            "message": message,
            "recommendations": [
                {"product_id": pid, "title": "LLM title", "price": price, "reason": f"because {pid}"}
                for pid, price in recs.items()
            ],
        }
    )
