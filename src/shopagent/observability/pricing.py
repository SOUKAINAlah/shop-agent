"""Coût d'une requête à partir des tokens par modèle et des tarifs de config.yaml."""
from __future__ import annotations

from typing import Any

from shopagent.config import load_config

PriceTable = dict[str, dict[str, float]]


def price_table(config: dict[str, Any] | None = None) -> PriceTable:
    """Tarifs USD / million de tokens : {"modèle": {"input": x, "output": y}}."""
    cfg = config or load_config()
    return cfg.get("pricing", {}).get("usd_per_million_tokens", {})


def cost_usd(
    tokens_by_model: dict[str, dict[str, int]], table: PriceTable | None = None
) -> tuple[float, list[str]]:
    """Coût équivalent payant (USD) et liste des modèles sans tarif (comptés à 0)."""
    table = table if table is not None else price_table()
    total, unknown = 0.0, []
    for model, tokens in tokens_by_model.items():
        price = table.get(model)
        if price is None:
            unknown.append(model)
            continue
        total += (tokens.get("input", 0) * price["input"] + tokens.get("output", 0) * price["output"]) / 1e6
    return round(total, 8), unknown
