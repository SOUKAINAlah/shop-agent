"""Adaptateur Anthropic (même interface que les autres clients).

ATTENTION : non testé, faute de clé API. Il convertit les messages au format OpenAI
vers le format Anthropic (system à part, blocs tool_use / tool_result).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anthropic

from shopagent.llm.base import LLMClient, LLMResponse, Message, ToolCall

JSON_INSTRUCTION = "Reply with a single valid JSON object only, with no text before or after it."


class AnthropicClient(LLMClient):
    """Client Anthropic Messages API. La clé n'est jamais journalisée."""

    def __init__(
        self, model: str, api_key: str, cache_dir: Path | None = None, max_tokens: int = 2048, timeout: float = 60.0
    ) -> None:
        super().__init__(model, cache_dir)
        self.max_tokens = max_tokens
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=0)

    def _complete(
        self, messages: list[Message], tools: list[dict[str, Any]] | None, json_mode: bool, temperature: float
    ) -> LLMResponse:
        system, converted = to_anthropic_messages(messages)
        if json_mode:
            system = f"{system}\n\n{JSON_INSTRUCTION}".strip()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": converted,
            "max_tokens": self.max_tokens,
            "temperature": temperature,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [to_anthropic_tool(t) for t in tools]
        reply = self._client.messages.create(**kwargs)

        text = "".join(b.text for b in reply.content if b.type == "text")
        tool_calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input)) for b in reply.content if b.type == "tool_use"
        ]
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
            model=reply.model,
        )


def to_anthropic_tool(tool: dict[str, Any]) -> dict[str, Any]:
    """Outil au format OpenAI {"type": "function", "function": {...}} -> format Anthropic."""
    fn = tool["function"]
    return {
        "name": fn["name"],
        "description": fn.get("description", ""),
        "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
    }


def to_anthropic_messages(messages: list[Message]) -> tuple[str, list[dict[str, Any]]]:
    """Sépare le(s) message(s) system et convertit assistant/tool vers les blocs Anthropic."""
    system_parts: list[str] = []
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "system":
            system_parts.append(m["content"])
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)  # plusieurs résultats d'outils dans un même tour
            else:
                out.append({"role": "user", "content": [block]})
        elif role == "assistant" and m.get("tool_calls"):
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m["tool_calls"]:
                args = tc["function"]["arguments"]
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": tc["id"],
                        "name": tc["function"]["name"],
                        "input": json.loads(args) if isinstance(args, str) else args,
                    }
                )
            out.append({"role": "assistant", "content": blocks})
        else:
            out.append({"role": role, "content": m["content"]})
    return "\n\n".join(system_parts), out
