"""Test de l'interface Streamlit avec faux moteur et faux agent (aucun réseau, aucun modèle chargé)."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from shopagent.agent.schemas import AgentResponse, Metadata, Recommendation
from tests.helpers import FakeEngine

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def fake_response(status="ok") -> AgentResponse:
    recs = [Recommendation(product_id="y1", title="Budget Yoga Mat", price=10.0, reason="Pas cher et antidérapant")]
    return AgentResponse(
        status=status,
        recommendations=recs if status == "ok" else [],
        message="Voici un tapis.",
        applied_filters={"max_price": 20.0},
        relaxations=["category dropped"],
        metadata=Metadata(
            version="B", latency_ms={"extraction": 400.0, "search": 90.0, "total": 1500.0}, input_tokens=300,
            output_tokens=50, llm_calls=2, tool_calls=1, guardrail_actions=["ghost product removed"],
            tokens_by_model={"openai/gpt-oss-120b": {"input": 300, "output": 50}}, trace_id="abc123",
        ),
    )


def make_app(monkeypatch, status="ok", error=None):
    import shopagent.agent.agent as agent_module

    calls = []

    def fake_run(message, version="B", **kwargs):
        calls.append((message, version))
        if error:
            raise error
        return fake_response(status)

    monkeypatch.setattr(agent_module, "get_engine", lambda: FakeEngine())
    monkeypatch.setattr(agent_module, "run_agent", fake_run)
    return AppTest.from_file(APP, default_timeout=30), calls


def search(at, text):
    at.run()
    at.text_area[0].set_value(text)
    next(b for b in at.button if b.label == "Rechercher").click()
    at.run()
    return at


def test_search_shows_card_filters_and_backstage(monkeypatch):
    at, calls = make_app(monkeypatch)
    search(at, "tapis de yoga pas cher")
    assert not at.exception
    assert calls == [("tapis de yoga pas cher", "B")]
    text = " ".join(m.value for m in at.markdown)
    assert "Budget Yoga Mat" in text and "10.00 $" in text
    assert "Prix max" in text  # filtres appliqués
    assert any("ghost product removed" in m.value for m in at.markdown)  # garde-fou dans les coulisses
    assert any("category dropped" in c.value for c in at.caption)  # relâchement


def test_version_choice_is_passed_to_agent(monkeypatch):
    at, calls = make_app(monkeypatch)
    at.run()
    at.sidebar.radio[0].set_value("A")
    search(at, "tente")
    assert calls[-1][1] == "A"


def test_example_button_fills_the_query(monkeypatch):
    at, _ = make_app(monkeypatch)
    at.run()
    next(b for b in at.button if b.label == "Yoga").click()
    at.run()
    assert "yoga" in at.text_area[0].value.lower()


def test_no_match_status_has_no_cards(monkeypatch):
    at, _ = make_app(monkeypatch, status="no_match")
    search(at, "tente à 3 dollars")
    assert not at.exception and any("Aucun produit" in w.value for w in at.warning)


def test_agent_error_shows_clean_message(monkeypatch):
    at, _ = make_app(monkeypatch, error=RuntimeError("secret detail"))
    search(at, "tente")
    assert not at.exception
    assert any("RuntimeError" in e.value for e in at.error)
    assert all("secret detail" not in e.value for e in at.error)
