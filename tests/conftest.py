"""Fixtures communes : les tests n'écrivent jamais dans le vrai logs/requests.jsonl."""
import pytest

from shopagent.observability import request_log


@pytest.fixture(autouse=True)
def _isolated_request_log(tmp_path, monkeypatch):
    monkeypatch.setattr(request_log, "LOG_PATH", tmp_path / "requests.jsonl")
