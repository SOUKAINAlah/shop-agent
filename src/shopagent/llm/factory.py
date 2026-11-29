"""Crée le bon client LLM pour un rôle (agent, extraction, judge, generator) d'après config.yaml."""
from __future__ import annotations

import os
from typing import Literal

from shopagent.config import ROOT, load_config
from shopagent.llm.base import LLMClient

Role = Literal["agent", "extraction", "judge", "generator"]


def get_llm(role: Role, use_cache: bool = True) -> LLMClient:
    """Lit `llm.<role>` (provider + model) et `providers.<provider>` dans config.yaml.

    La clé API vient de l'environnement (.env) ; seul le NOM de la variable apparaît dans les erreurs.
    """
    cfg = load_config()
    try:
        role_cfg = cfg["llm"][role]
    except KeyError:
        raise ValueError(f"rôle LLM inconnu: {role!r} (attendu: agent, extraction, judge ou generator)") from None
    provider, model = role_cfg["provider"], role_cfg["model"]
    if not model:
        raise ValueError(f"llm.{role}.model est vide dans config.yaml")
    try:
        provider_cfg = cfg["providers"][provider]
    except KeyError:
        raise ValueError(f"fournisseur inconnu dans config.yaml: {provider!r}") from None

    key_env = provider_cfg["api_key_env"]
    api_key = os.environ.get(key_env)
    if not api_key:
        raise RuntimeError(f"variable d'environnement {key_env} absente (voir .env.example)")
    cache_dir = ROOT / cfg["paths"]["llm_cache"] if use_cache else None

    if provider == "anthropic":
        from shopagent.llm.anthropic_client import AnthropicClient

        return AnthropicClient(model, api_key, cache_dir=cache_dir)
    from shopagent.llm.openai_compat import OpenAICompatClient  # groq, gemini, tout service compatible

    return OpenAICompatClient(
        model, api_key, base_url=provider_cfg.get("base_url"), cache_dir=cache_dir, params=role_cfg.get("params")
    )
