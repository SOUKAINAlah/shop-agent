"""Interface commune des fournisseurs LLM, avec cache disque et retries.

Les messages sont au format OpenAI : {"role": "system"|"user"|"assistant"|"tool", "content": ...}.
Chaque fournisseur n'implémente que `_complete()` ; le cache, les retries, la mesure de
latence et la gestion des erreurs sont écrits une seule fois ici.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from tenacity import (
    RetryCallState,
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger(__name__)

Message = dict[str, Any]


class ToolCall(BaseModel):
    """Un appel d'outil demandé par le modèle."""

    id: str
    name: str
    arguments: dict[str, Any]


class LLMResponse(BaseModel):
    """Réponse normalisée, identique quel que soit le fournisseur."""

    text: str = ""
    tool_calls: list[ToolCall] = []
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    model: str = ""
    cached: bool = False
    retries: int = 0  # relances après 429 / 5xx / coupure réseau pour obtenir cette réponse


def is_retryable(exc: BaseException) -> bool:
    """Vrai pour les erreurs temporaires : 429 (quota), 5xx (serveur), timeouts et coupures réseau."""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    return any(word in type(exc).__name__ for word in ("Timeout", "Connection"))


def retry_after_seconds(exc: BaseException | None) -> float:
    """Délai demandé par le serveur (en-tête Retry-After d'un 429), 0 si absent."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        return max(0.0, float(headers.get("retry-after"))) if headers else 0.0
    except (TypeError, ValueError):
        return 0.0


_backoff = wait_exponential(multiplier=1, min=1, max=30)


def wait_with_server_hint(state: RetryCallState) -> float:
    """Backoff exponentiel, mais jamais plus court que ce que le serveur demande."""
    exc = state.outcome.exception() if state.outcome else None
    return max(_backoff(state), min(retry_after_seconds(exc) + 0.5, 60.0))


class LLMClient(ABC):
    """Client LLM abstrait. Les sous-classes implémentent `_complete()`."""

    def __init__(
        self, model: str, cache_dir: Path | None = None, max_attempts: int = 6, params: dict[str, Any] | None = None
    ) -> None:
        self.model = model
        self.params = params or {}  # paramètres propres au fournisseur (ex. reasoning_effort)
        self.cache_dir = cache_dir
        self.max_attempts = max_attempts

    @abstractmethod
    def _complete(
        self, messages: list[Message], tools: list[dict[str, Any]] | None, json_mode: bool, temperature: float
    ) -> LLMResponse:
        """Un appel réseau au fournisseur (sans cache ni retry)."""

    def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        temperature: float = 0,
    ) -> LLMResponse:
        """Envoie la conversation au modèle ; lit/écrit le cache disque, réessaie sur 429 et 5xx."""
        key = self._cache_key(messages, tools, json_mode, temperature)
        cached = self._cache_read(key)
        if cached is not None:
            return cached

        retrying = retry(
            retry=retry_if_exception(is_retryable),
            wait=wait_with_server_hint,
            stop=stop_after_attempt(self.max_attempts),
            before_sleep=before_sleep_log(log, logging.WARNING),
            reraise=True,
        )
        t0 = time.perf_counter()
        attempt = retrying(self._complete)
        response = attempt(messages, tools, json_mode, temperature)
        response.retries = attempt.statistics.get("attempt_number", 1) - 1
        response.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        response.model = response.model or self.model
        self._cache_write(key, response)
        return response

    # --- cache -------------------------------------------------------------------------
    def _cache_key(self, messages, tools, json_mode: bool, temperature: float) -> str:
        """Hash du modèle, des messages, des outils et des paramètres (jamais de clé API)."""
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "json_mode": json_mode,
            "temperature": temperature,
        }
        if self.params:  # seulement si définis : les anciennes entrées de cache restent valables
            payload["params"] = self.params
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _cache_read(self, key: str) -> LLMResponse | None:
        if self.cache_dir is None:
            return None
        path = self.cache_dir / f"{key}.json"
        try:
            response = LLMResponse.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        response.cached = True
        response.latency_ms = 0.0
        response.retries = 0
        return response

    def _cache_write(self, key: str, response: LLMResponse) -> None:
        if self.cache_dir is None:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(response.model_dump_json(), encoding="utf-8")
