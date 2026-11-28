"""Client pour toute API compatible OpenAI (Groq, Gemini, ...)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openai import OpenAI

from shopagent.llm.base import LLMClient, LLMResponse, Message, ToolCall


class OpenAICompatClient(LLMClient):
    """Utilise le paquet `openai` avec un `base_url` configurable. La clé n'est jamais journalisée."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str | None = None,
        cache_dir: Path | None = None,
        timeout: float = 60.0,
        params: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(model, cache_dir, params=params)
        # max_retries=0 : les retries sont gérés par tenacity dans LLMClient.chat()
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)

    def _complete(
        self, messages: list[Message], tools: list[dict[str, Any]] | None, json_mode: bool, temperature: float
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            **self.params,
        }
        if tools:
            kwargs["tools"] = tools
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        completion = self._client.chat.completions.create(**kwargs)

        message = completion.choices[0].message
        tool_calls = [
            ToolCall(id=tc.id, name=tc.function.name, arguments=_parse_arguments(tc.function.arguments))
            for tc in (message.tool_calls or [])
        ]
        usage = completion.usage
        return LLMResponse(
            text=message.content or "",
            tool_calls=tool_calls,
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            model=completion.model or self.model,
        )


def _parse_arguments(raw: str | None) -> dict[str, Any]:
    """Les arguments d'outil arrivent en texte JSON ; en cas d'échec on garde le texte brut."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return parsed if isinstance(parsed, dict) else {"_raw": raw}
