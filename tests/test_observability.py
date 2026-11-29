"""Journal des requêtes et calcul du coût (aucun réseau)."""
import json

import pytest

from shopagent.agent.agent import run_agent
from shopagent.observability import request_log
from shopagent.observability.pricing import cost_usd, price_table
from tests.helpers import FakeEngine, ScriptedLLM, answer, extraction, tool_call

TABLE = {"m1": {"input": 1.0, "output": 2.0}}


def read_log():
    return [json.loads(line) for line in request_log.LOG_PATH.read_text(encoding="utf-8").splitlines()]


def test_cost_usd_per_million_tokens():
    cost, unknown = cost_usd({"m1": {"input": 1_000_000, "output": 500_000}}, TABLE)
    assert cost == 2.0 and unknown == []


def test_cost_usd_reports_unknown_models():
    cost, unknown = cost_usd({"m1": {"input": 1_000_000, "output": 0}, "zzz": {"input": 5, "output": 5}}, TABLE)
    assert cost == 1.0 and unknown == ["zzz"]


def test_config_has_prices_for_agent_extraction_and_claude_models():
    table = price_table()
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "claude-haiku-5-5", "claude-sonnet-5-5"):
        assert table[model]["input"] > 0 and table[model]["output"] > 0


def test_run_agent_writes_one_json_line_per_call():
    engine = FakeEngine()
    run_agent("yoga mat", "B", engine=engine, agent_llm=ScriptedLLM([tool_call(query="yoga mat"), answer(y1=10, y2=20, y3=60)]),
              extraction_llm=ScriptedLLM([extraction()]))
    (record,) = read_log()
    assert record["version"] == "B" and record["status"] == "ok" and record["tool_calls"] == 1 and len(record["trace_id"]) == 12
    assert {"timestamp", "latency_ms", "tokens_by_model", "cost_usd_equivalent", "tool_calls",
            "guardrails", "errors"} <= record.keys()
    assert record["cost_usd_actual"] == 0.0
    assert record["tokens_by_model"]["scripted"] == {"input": 300, "output": 50}  # extraction + outil + réponse
    assert "extraction" in record["latency_ms"] and "total" in record["latency_ms"]


def test_trace_id_in_response_matches_log():
    response = run_agent("yoga mat", "A", engine=FakeEngine(), agent_llm=ScriptedLLM([answer(y1=10)]))
    assert read_log()[0]["trace_id"] == response.metadata.trace_id


def test_failed_request_is_logged_then_reraised():
    llm = ScriptedLLM([RuntimeError("boom gsk_abcdefghij1234")])
    with pytest.raises(RuntimeError):
        run_agent("yoga mat", "A", engine=FakeEngine(), agent_llm=llm)
    (record,) = read_log()
    assert record["status"] == "error" and "boom" in record["errors"][0]
    assert "abcdefghij1234" not in json.dumps(record)  # la clé est masquée


def test_log_failure_never_breaks_the_request(monkeypatch, tmp_path):
    monkeypatch.setattr(request_log, "LOG_PATH", tmp_path)  # un dossier : l'écriture échoue
    response = run_agent("yoga mat", "A", engine=FakeEngine(), agent_llm=ScriptedLLM([answer(y1=10)]))
    assert response.status in ("ok", "partial")
