"""Tests du cache disque et des retries de LLMClient (client simulé, aucun appel réseau)."""
import pytest

from shopagent.llm.anthropic_client import to_anthropic_messages, to_anthropic_tool
from shopagent.llm.base import LLMClient, LLMResponse, is_retryable


class HttpError(Exception):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class FlakyLLM(LLMClient):
    """Échoue avec les erreurs données, puis répond."""

    def __init__(self, errors, cache_dir=None) -> None:
        super().__init__("fake-model", cache_dir=cache_dir, max_attempts=4)
        self.errors = list(errors)
        self.calls = 0

    def _complete(self, messages, tools, json_mode, temperature):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return LLMResponse(text="ok", input_tokens=3, output_tokens=2)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda _s: None)  # pas d'attente réelle


def test_is_retryable():
    assert is_retryable(HttpError(429)) and is_retryable(HttpError(503))
    assert not is_retryable(HttpError(400)) and not is_retryable(HttpError(401))
    assert is_retryable(type("APITimeoutError", (Exception,), {})())
    assert not is_retryable(ValueError("x"))


def test_retries_on_429_then_succeeds():
    llm = FlakyLLM([HttpError(429), HttpError(500)])
    assert llm.chat([{"role": "user", "content": "hi"}]).text == "ok"
    assert llm.calls == 3


def test_response_reports_number_of_retries(tmp_path):
    llm = FlakyLLM([HttpError(429), HttpError(500)], cache_dir=tmp_path)
    msgs = [{"role": "user", "content": "hi"}]
    assert llm.chat(msgs).retries == 2
    assert llm.chat(msgs).retries == 0  # lue depuis le cache : aucune relance cette fois
    assert FlakyLLM([]).chat([{"role": "user", "content": "x"}]).retries == 0


def test_no_retry_on_client_error():
    llm = FlakyLLM([HttpError(400)])
    with pytest.raises(HttpError):
        llm.chat([{"role": "user", "content": "hi"}])
    assert llm.calls == 1


def test_gives_up_after_max_attempts():
    llm = FlakyLLM([HttpError(429)] * 10)
    with pytest.raises(HttpError):
        llm.chat([{"role": "user", "content": "hi"}])
    assert llm.calls == 4


def test_cache_hit_avoids_second_call(tmp_path):
    llm = FlakyLLM([], cache_dir=tmp_path)
    msgs = [{"role": "user", "content": "hi"}]
    first = llm.chat(msgs)
    second = llm.chat(msgs)
    assert llm.calls == 1
    assert not first.cached and second.cached and second.text == "ok"


def test_cache_key_depends_on_parameters(tmp_path):
    llm = FlakyLLM([], cache_dir=tmp_path)
    msgs = [{"role": "user", "content": "hi"}]
    llm.chat(msgs)
    llm.chat(msgs, temperature=0.7)
    llm.chat(msgs, json_mode=True)
    llm.chat([{"role": "user", "content": "other"}])
    assert llm.calls == 4


def test_anthropic_message_conversion():
    tool = {"type": "function", "function": {"name": "search", "description": "d", "parameters": {"type": "object"}}}
    assert to_anthropic_tool(tool) == {"name": "search", "description": "d", "input_schema": {"type": "object"}}
    system, msgs = to_anthropic_messages(
        [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "t1", "type": "function", "function": {"name": "search", "arguments": '{"q": "x"}'}}]},
            {"role": "tool", "tool_call_id": "t1", "content": "result"},
        ]
    )
    assert system == "S"
    assert msgs[1]["content"][0] == {"type": "tool_use", "id": "t1", "name": "search", "input": {"q": "x"}}
    assert msgs[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "result"}]}
