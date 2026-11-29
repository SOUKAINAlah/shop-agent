"""Tests des métriques règles sur de petits exemples."""
import pytest

from eval.metrics_rules import (
    budget_check,
    budget_respected,
    category_respected,
    evaluate_rules,
    hallucinated_ids,
    status_correct,
)

CATALOG = {
    "p10": {"price": 10.0, "category": "Yoga"},
    "p30": {"price": 30.0, "category": "Yoga"},
    "p80": {"price": 80.0, "category": "Golf"},
}


def rec(pid: str, out_of_budget: bool = False) -> dict:
    return {"product_id": pid, "out_of_budget": out_of_budget}


def test_budget_respected_inside_and_outside() -> None:
    assert budget_respected([rec("p10"), rec("p30")], CATALOG, None, 30) is True  # 30 <= 30 : borne incluse
    assert budget_respected([rec("p10"), rec("p80")], CATALOG, None, 30) is False
    assert budget_respected([rec("p10")], CATALOG, 20, 50) is False  # sous le minimum
    assert budget_respected([rec("p30")], CATALOG, 20, 50) is True


def test_budget_none_when_no_budget() -> None:
    assert budget_respected([rec("p80")], CATALOG, None, None) is None


def test_alternative_counted_apart() -> None:
    check = budget_check([rec("p10"), rec("p80", out_of_budget=True)], CATALOG, None, 30)
    assert check == {"checked": 1, "violations": 0, "alternatives": 1}
    assert budget_respected([rec("p80", out_of_budget=True)], CATALOG, None, 30) is True


def test_budget_ignores_unknown_ids() -> None:
    assert budget_check([rec("zzz")], CATALOG, None, 5) == {"checked": 0, "violations": 0, "alternatives": 0}


def test_category_share() -> None:
    assert category_respected([rec("p10"), rec("p80")], CATALOG, "Yoga") == 0.5
    assert category_respected([rec("p10")], CATALOG, None) is None
    assert category_respected([], CATALOG, "Yoga") is None


def test_status_correct() -> None:
    assert status_correct("ok", "ok") and status_correct("partial", "ok")
    assert not status_correct("no_match", "ok")
    assert status_correct("no_match", "no_match") and not status_correct("ok", "no_match")
    assert status_correct("out_of_scope", "out_of_scope")
    assert not status_correct("no_match", "out_of_scope")  # strict
    assert not status_correct(None, "ok")


def test_hallucination() -> None:
    assert hallucinated_ids([rec("p10"), rec("fake")], CATALOG) == ["fake"]
    assert hallucinated_ids([rec("p10")], CATALOG) == []


def response(status: str, recs: list, tokens=(100, 50), total_ms=1234.0) -> dict:
    return {"status": status, "recommendations": recs,
            "metadata": {"latency_ms": {"total": total_ms}, "input_tokens": tokens[0],
                         "output_tokens": tokens[1], "llm_calls": 2}}


def test_evaluate_rules_full() -> None:
    query = {"expected_status": "ok", "max_price": 30, "min_price": None, "expected_category": "Yoga"}
    out = evaluate_rules(response("ok", [rec("p10"), rec("p80")]), query, CATALOG)
    assert out["status_correct"] is True and out["budget_respected"] is False
    assert out["budget_violations"] == 1 and out["category_share"] == 0.5
    assert out["tokens"] == 150 and out["latency_ms"] == 1234.0 and out["n_recs"] == 2
    assert out["hallucination"] is False and out["recs_when_none_expected"] is False


def test_evaluate_rules_impossible_with_recommendation() -> None:
    query = {"expected_status": "no_match", "max_price": 5}
    bad = evaluate_rules(response("ok", [rec("p10")]), query, CATALOG)
    assert bad["recs_when_none_expected"] is True and bad["status_correct"] is False
    alt = evaluate_rules(response("no_match", [rec("p10", out_of_budget=True)]), query, CATALOG)
    assert alt["recs_when_none_expected"] is False and alt["status_correct"] is True


def test_evaluate_rules_error_response() -> None:
    out = evaluate_rules(None, {"expected_status": "ok"}, CATALOG)
    assert out["error"] is True and out["status_correct"] is False and out["n_recs"] == 0


def test_sign_test_p() -> None:
    from eval.metrics_rules import sign_test_p

    assert sign_test_p(0, 0) == 1.0
    assert sign_test_p(5, 5) == 1.0
    # 8 victoires, 0 défaite : p = 2 * (1/2^8) = 0.0078125
    assert sign_test_p(8, 0) == pytest.approx(2 / 256)
    # 7-1 : tail = (1 + 8)/256, p = 18/256
    assert sign_test_p(7, 1) == pytest.approx(18 / 256)
    assert sign_test_p(1, 7) == sign_test_p(7, 1)
