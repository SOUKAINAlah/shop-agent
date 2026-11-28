"""Tests unitaires des garde-fous (fonctions pures, aucun réseau)."""
from shopagent.agent.guardrails import (
    apply_catalog_data,
    apply_guardrails,
    drop_out_of_budget,
    drop_unseen,
    format_budget,
    is_out_of_budget,
    matches_must_have,
    out_of_scope_response,
    pick_cheapest_alternative,
)
from shopagent.agent.schemas import Constraints, LLMAnswer, Metadata, Recommendation
from tests.helpers import CATALOG

SEEN = {p.product_id: p for p in CATALOG}


def rec(pid: str, price: float = 0.0) -> Recommendation:
    return Recommendation(product_id=pid, price=price, reason="r")


def test_1_unseen_product_is_removed():
    kept, actions = drop_unseen([rec("y1"), rec("ghost")], SEEN)
    assert [r.product_id for r in kept] == ["y1"]
    assert "ghost" in actions[0]


def test_1_duplicates_are_removed():
    kept, _ = drop_unseen([rec("y1"), rec("y1")], SEEN)
    assert len(kept) == 1


def test_2_price_is_replaced_by_catalog_price():
    out = apply_catalog_data([rec("y3", price=1.0)], SEEN)
    assert out[0].price == 60 and out[0].title == "Premium Yoga Mat"


def test_2_budget_is_rechecked_with_catalog_price():
    # le LLM annonce 10 $ mais le catalogue dit 60 $ : hors budget (max 50) -> retiré
    recs = apply_catalog_data([rec("y3", price=10.0), rec("y1", price=10.0)], SEEN)
    kept, actions = drop_out_of_budget(recs, None, 50)
    assert [r.product_id for r in kept] == ["y1"]
    assert "outside budget" in actions[0]


def test_budget_bounds():
    assert is_out_of_budget(5, 10, 50) and is_out_of_budget(60, 10, 50)
    assert not is_out_of_budget(10, 10, 50) and not is_out_of_budget(50, 10, 50)
    assert not is_out_of_budget(5, None, None)


def test_3_out_of_scope_refusal_in_client_language():
    meta = Metadata(version="B")
    fr = out_of_scope_response("fr", meta)
    en = out_of_scope_response("en", meta)
    other = out_of_scope_response("de", meta)  # langue inconnue -> anglais
    assert fr.status == "out_of_scope" and fr.recommendations == []
    assert "assistant" in fr.message and "je" in fr.message.lower()
    assert other.message == en.message


def test_4_no_product_in_budget_gives_no_match_and_one_flagged_alternative():
    c = Constraints(query_en="tent", max_price=5, language="en")
    answer = LLMAnswer(status="ok", recommendations=[rec("t1")])  # t1 coûte 100 $ : hors budget
    alt = lambda: pick_cheapest_alternative([SEEN["t2"], SEEN["t1"]], None, 5, "en")  # noqa: E731
    out = apply_guardrails(answer, SEEN, c, find_alternative=alt)
    assert out.status == "no_match"
    assert len(out.recommendations) == 1
    only = out.recommendations[0]
    assert only.product_id == "t1" and only.out_of_budget  # la moins chère, signalée
    assert "OUTSIDE" in out.message and "$5" in out.message


def test_4_message_is_in_client_language():
    c = Constraints(query_en="tente", max_price=5, language="fr")
    out = apply_guardrails(
        LLMAnswer(status="no_match"), SEEN, c,
        find_alternative=lambda: pick_cheapest_alternative([SEEN["t1"]], None, 5, "fr"),
    )
    assert "HORS" in out.message and "budget" in out.message


def test_4_no_alternative_without_budget_keeps_llm_honest_message():
    c = Constraints(query_en="stove", language="en")
    out = apply_guardrails(
        LLMAnswer(status="no_match", message="No stove in the catalog."), SEEN, c,
        find_alternative=lambda: pick_cheapest_alternative([SEEN["t1"]], None, None),  # sans budget : None
    )
    assert out.status == "no_match" and out.recommendations == []
    assert out.message == "No stove in the catalog."


def test_alternative_must_really_be_out_of_budget():
    assert pick_cheapest_alternative([SEEN["y1"]], None, 50) is None  # y1 (10 $) est dans le budget


def test_status_ok_with_three_and_partial_with_fewer():
    c = Constraints(query_en="yoga mat", language="en")
    three = apply_guardrails(LLMAnswer(recommendations=[rec("y1"), rec("y2"), rec("y3")], message="Nice"), SEEN, c)
    assert three.status == "ok" and three.message == "Nice"
    one = apply_guardrails(LLMAnswer(recommendations=[rec("y1")], message="Nice"), SEEN, c)
    assert one.status == "partial"


def test_message_replaced_when_a_product_was_removed():
    c = Constraints(query_en="yoga mat", language="fr")
    out = apply_guardrails(LLMAnswer(recommendations=[rec("y1"), rec("ghost")], message="Je recommande ghost"), SEEN, c)
    assert [r.product_id for r in out.recommendations] == ["y1"]
    assert "ghost" not in out.message and out.actions


def test_never_more_than_three_recommendations():
    c = Constraints(query_en="reel", language="en")
    out = apply_guardrails(LLMAnswer(recommendations=[rec(p) for p in ("f1", "f2", "f3", "f4")]), SEEN, c)
    assert len(out.recommendations) == 3


def test_format_budget():
    assert format_budget(None, 5, "fr") == "au plus 5 $"
    assert format_budget(10, 50, "en") == "$10 to $50"


def test_4_alternative_respects_must_have():
    # t1 est la moins chère mais n'est pas « family » : on prend t2, qui l'est
    t1, t2 = SEEN["t1"], SEEN["t2"]
    assert pick_cheapest_alternative([t1, t2], None, 5, "en", ["family"]).product_id == "t2"
    assert pick_cheapest_alternative([t1, t2], None, 5, "en", ["4-person"]).product_id == "t1"


def test_4_no_alternative_when_nothing_satisfies_must_have():
    assert pick_cheapest_alternative([SEEN["t1"], SEEN["t2"]], None, 5, "en", ["waterproof"]) is None


def test_must_have_matching_is_word_based_and_tolerant():
    t1 = SEEN["t1"]  # titre « 4-Person Tent »
    assert matches_must_have(t1, ["4 person"]) and matches_must_have(t1, ["4-Person", "tents"])
    assert matches_must_have(t1, [])
    assert not matches_must_have(t1, ["6-person"])
