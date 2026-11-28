"""Test du serveur MCP : démarre le vrai serveur en stdio et l'interroge avec le client du SDK."""
import json
import sys

import pytest
from mcp import Client, StdioServerParameters

from shopagent.config import ROOT

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (ROOT / "data/index/chroma").exists(), reason="index absent (lancer shopagent.search.build_index)"
    ),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


def server_params(tmp_path) -> StdioServerParameters:
    # cwd = un dossier quelconque : le serveur doit fonctionner sans être lancé depuis le projet
    return StdioServerParameters(command=sys.executable, args=["-m", "shopagent.mcp_server.server"], cwd=tmp_path)


async def test_server_lists_tools_resource_and_searches(tmp_path):
    async with Client(server_params(tmp_path), read_timeout_seconds=120) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == {"search_products", "get_product_details"}
        description = tools["search_products"].description
        assert "ENGLISH" in description and "USD" in description and "Yoga" in description

        result = await client.call_tool("search_products", {"query": "yoga mat", "max_price": 30})
        assert not result.is_error
        data = result.structured_content
        assert data["count"] > 0
        assert all(card["price"] <= 30 for card in data["results"])  # le filtre de prix est appliqué
        assert any("yoga" in card["title"].lower() for card in data["results"])

        product_id = data["results"][0]["product_id"]
        details = await client.call_tool("get_product_details", {"product_id": product_id})
        assert not details.is_error and details.structured_content["product_id"] == product_id

        bad = await client.call_tool("get_product_details", {"product_id": "does-not-exist"})
        assert bad.is_error  # erreur d'outil propre, le serveur ne plante pas

        resources = await client.list_resources()
        assert "catalog://categories" in [str(r.uri) for r in resources.resources]
        content = (await client.read_resource("catalog://categories")).contents[0]
        categories = json.loads(content.text)
        assert len(categories) == 20 and {"category", "product_count", "median_price_usd"} <= set(categories[0])
