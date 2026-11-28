"""Serveur MCP (transport stdio) : expose le catalogue à Claude Desktop ou à tout client MCP.

IMPORTANT : en stdio, stdout est le canal du protocole MCP. Il ne faut JAMAIS y écrire autre
chose que du MCP : aucun print(), et tous les logs vont sur stderr.

Lancement : python -m shopagent.mcp_server.server
Tous les chemins viennent de ROOT (config.py) : le serveur peut être lancé depuis n'importe quel
dossier (Claude Desktop ne le lance pas depuis le dossier du projet).
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
import time
from typing import Any

# Les modèles sont déjà dans le cache local (téléchargés par build_index) : inutile de contacter
# Hugging Face à chaque démarrage (plus rapide, fonctionne hors ligne). Surchargeable : HF_HUB_OFFLINE=0.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from mcp.server.mcpserver import MCPServer

from shopagent.agent.tools import CATEGORIES, ToolExecutor
from shopagent.search.engine import Product, SearchEngine

log = logging.getLogger("shopagent.mcp")
_engine: SearchEngine | None = None

_CATEGORY_LIST = ", ".join(CATEGORIES)

SERVER_INSTRUCTIONS = (
    "Product catalog of ~3000 sports & outdoor items (Amazon Reviews 2023). "
    "The catalog is in ENGLISH and prices are in US DOLLARS: write queries in English and convert "
    "other currencies before filtering. Use search_products to find products, then get_product_details "
    "for the full details of one product."
)

SEARCH_DESCRIPTION = (
    "Search the sports & outdoor product catalog and return the best matching products. "
    "Use it whenever the user wants to find, compare or get recommendations for a product to buy. "
    "The catalog is in ENGLISH: write `query` in English as product keywords (e.g. 'lightweight "
    "backpacking tent'), even if the user speaks another language. Prices are in US DOLLARS (USD). "
    "Optional filters: `min_price` / `max_price` (USD), `category` (exactly one of: "
    f"{_CATEGORY_LIST}). If a category yields fewer than 3 results it is dropped automatically "
    "(see the `note` field); price filters are never relaxed. "
    "Returns compact cards: product_id, title, price, category, rating, n_ratings, 2 features. "
    "Use get_product_details with a product_id for more. Default k=5, max 20."
)
DETAILS_DESCRIPTION = (
    "Get the full record of one product from its product_id (as returned by search_products): "
    "title, price in USD, rating, number of ratings, store, category, all features, description "
    "and image URL. Use it to answer detailed questions about a specific product."
)

mcp = MCPServer("shopagent", instructions=SERVER_INSTRUCTIONS)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {"level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        data.update(getattr(record, "fields", {}))
        return json.dumps(data, ensure_ascii=False)


def _setup_logging() -> None:
    """Logs JSON sur stderr uniquement (jamais stdout)."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


def get_engine() -> SearchEngine:
    """Moteur de recherche chargé une seule fois (au démarrage ; ici en secours si pas encore chargé)."""
    global _engine
    if _engine is None:
        # Les bibliothèques (sentence-transformers, chroma...) pourraient écrire sur stdout : on le
        # redirige vers stderr le temps du chargement, puis on le restaure avant de servir.
        with contextlib.redirect_stdout(sys.stderr):
            t0 = time.perf_counter()
            engine = SearchEngine()
            engine.search("warm up", mode="B", k=1)  # charge les modèles pour que le 1er appel soit rapide
        log.info("engine loaded", extra={"fields": {"seconds": round(time.perf_counter() - t0, 1)}})
        _engine = engine
    return _engine


@mcp.tool(name="search_products", description=SEARCH_DESCRIPTION)
def search_products(
    query: str,
    max_price: float | None = None,
    min_price: float | None = None,
    category: str | None = None,
    k: int = 5,
) -> dict[str, Any]:
    """Search the catalog (English query, USD prices). See the tool description for details."""
    t0 = time.perf_counter()
    args = {"query": query, "max_price": max_price, "min_price": min_price, "category": category, "k": k}
    result = json.loads(ToolExecutor(get_engine(), mode="B").execute("search_products", args))
    log.info(
        "search_products",
        extra={"fields": {"query": query, "k": k, "count": result.get("count"),
                          "ms": round((time.perf_counter() - t0) * 1000)}},
    )
    if "error" in result:
        raise ValueError(result["error"])  # le client MCP reçoit une erreur d'outil (isError)
    return result


@mcp.tool(name="get_product_details", description=DETAILS_DESCRIPTION)
def get_product_details(product_id: str) -> Product:
    """Full record of one product from its product_id."""
    product = get_engine().get_product(product_id)
    log.info("get_product_details", extra={"fields": {"product_id": product_id, "found": product is not None}})
    if product is None:
        raise ValueError(f"unknown product_id: {product_id!r}")
    return product


@mcp.resource(
    "catalog://categories",
    name="categories",
    description="The 20 valid product categories with their number of products and median price (USD).",
    mime_type="application/json",
)
def list_categories() -> str:
    """Catégories valides, nombre de produits et prix médian (USD) de chacune."""
    df = get_engine().df
    stats = df.groupby("category")["price"].agg(["count", "median"]).sort_index()
    rows = [
        {"category": cat, "product_count": int(row["count"]), "median_price_usd": round(float(row["median"]), 2)}
        for cat, row in stats.iterrows()
    ]
    return json.dumps(rows, ensure_ascii=False)


def main() -> None:
    """Charge le moteur puis sert en stdio."""
    _setup_logging()
    get_engine()  # chargé une seule fois, avant d'accepter les requêtes
    log.info("serving on stdio")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
