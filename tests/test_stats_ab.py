"""Tests des statistiques A/B sur des exemples calculés à la main."""
import math

import pytest

from eval.stats_ab import (
    bootstrap_ci,
    classify_failures,
    cohens_dz,
    mcnemar_exact,
    paired_binary,
    paired_scores,
    rank_biserial,
    wilcoxon_paired,
)


def test_bootstrap_ci_constant_diffs_is_degenerate() -> None:
    assert bootstrap_ci([1.0] * 12, n_boot=500) == (1.0, 1.0)


def test_bootstrap_ci_is_reproducible_and_contains_mean() -> None:
    diffs = [1, 2, 0, 3, -1, 2, 1, 0, 2, 1]
    ci = bootstrap_ci(diffs, n_boot=2000)
    assert ci == bootstrap_ci(diffs, n_boot=2000)  # graine fixe
    assert ci[0] < sum(diffs) / len(diffs) < ci[1]
    assert bootstrap_ci(diffs, n_boot=2000, seed=1) != ci


def test_bootstrap_ci_empty() -> None:
    assert all(math.isnan(x) for x in bootstrap_ci([]))


def test_wilcoxon_all_zero_is_one() -> None:
    assert wilcoxon_paired([0, 0, 0]) == 1.0


def test_wilcoxon_all_positive_small_exact() -> None:
    # 6 différences toutes positives : p exact bilatéral = 2 / 2^6 = 0.03125
    assert wilcoxon_paired([1, 2, 3, 4, 5, 6]) == pytest.approx(0.03125)


def test_rank_biserial() -> None:
    assert rank_biserial([1, 2, 3]) == 1.0
    assert rank_biserial([-1, -2]) == -1.0
    assert rank_biserial([0, 0]) == 0.0
    # |d| = 1, 2, 3 -> rangs 1, 2, 3 ; W+ = 1 + 3 = 4, W- = 2 -> (4 - 2) / 6
    assert rank_biserial([1, -2, 3]) == pytest.approx(1 / 3)


def test_cohens_dz() -> None:
    # moyenne 2, écart-type (ddof=1) de [1, 3] = sqrt(2) -> 2 / sqrt(2)
    assert cohens_dz([1, 3]) == pytest.approx(math.sqrt(2))
    assert math.isnan(cohens_dz([2, 2, 2]))
    assert math.isnan(cohens_dz([1]))


def test_mcnemar_exact() -> None:
    a = [False] * 8 + [True] * 2
    b = [True] * 8 + [True] * 2
    r = mcnemar_exact(a, b)
    assert (r["only_a"], r["only_b"]) == (0, 8)
    assert r["p"] == pytest.approx(2 / 256)  # 2 * (1/2^8)
    assert mcnemar_exact([True, False], [True, False])["p"] == 1.0  # aucune discordante
    sym = mcnemar_exact([True, False, True, False], [False, True, False, True])
    assert sym["p"] == 1.0  # 2 contre 2


def test_paired_summaries() -> None:
    s = paired_scores([2, 3, 4, 3], [4, 4, 4, 5])
    assert s["n"] == 4 and s["mean_a"] == 3.0 and s["mean_b"] == 4.25 and s["diff"] == pytest.approx(1.25)
    b = paired_binary([True, False, False, True], [True, True, True, True])
    assert b["rate_a"] == 0.5 and b["rate_b"] == 1.0 and b["diff"] == pytest.approx(0.5)
    assert (b["only_a"], b["only_b"]) == (0, 2)


def rules(**kw) -> dict:
    base = {"error": False, "status": "ok", "status_correct": True, "n_recs": 2, "budget_violations": 0,
            "category_share": 1.0, "hallucination": False, "recs_when_none_expected": False}
    return {**base, **kw}


def test_classify_failures() -> None:
    assert classify_failures(rules(), {"relevance": 5, "faithfulness": 5}, "ok") == []
    assert classify_failures(rules(error=True), None, "ok") == ["erreur (crash)"]
    assert classify_failures(rules(status="out_of_scope", status_correct=False, n_recs=0), None, "ok") == [
        "faux refus (out_of_scope à tort)"]
    assert classify_failures(rules(status="no_match", n_recs=0), None, "ok") == [
        "faux no_match (produit existant non trouvé)"]
    got = classify_failures(rules(budget_violations=1, category_share=0.5), {"relevance": 2, "faithfulness": 1}, "ok")
    assert got == ["hors budget", "mauvaise catégorie", "produit non pertinent", "explication infidèle"]
    got = classify_failures(rules(status="ok", status_correct=False, recs_when_none_expected=True), None, "no_match")
    assert got == ["reco à tort (impossible / hors sujet)", "mauvais statut"]
    # relevance n'est pas évaluée comme un échec quand aucun produit n'était attendu
    assert classify_failures(rules(status="no_match", n_recs=0), {"relevance": 1, "faithfulness": None}, "no_match") == []


def test_wilson_interval() -> None:
    from eval.posthoc_extractor import wilson

    lo, hi = wilson(0, 10)
    assert lo == 0.0 and 0.25 < hi < 0.35  # 0/10 : borne haute ≈ 0.28
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(0.237, abs=0.01) and hi == pytest.approx(0.763, abs=0.01)
    assert math.isnan(wilson(0, 0)[0])


def test_two_opinions_rule() -> None:
    from eval.posthoc_extractor import two_opinions
    from tests.helpers import FakeHTTPError, ScriptedLLM, extraction

    yes, no = extraction(), extraction(query_en="", in_scope=False)
    assert two_opinions("x", ScriptedLLM([yes]), ScriptedLLM([]))[1] == "accepté (1er avis)"
    assert two_opinions("x", ScriptedLLM([no]), ScriptedLLM([yes]))[1] == "accepté (2e avis contredit le 1er)"
    c, outcome = two_opinions("x", ScriptedLLM([no]), ScriptedLLM([no]))
    assert outcome == "refusé (2 avis concordants)" and not c.in_scope
    assert two_opinions("x", ScriptedLLM([no]), ScriptedLLM([FakeHTTPError(500)]))[1] == "refusé (2e avis en échec)"


def test_cohen_kappa_hand_computed() -> None:
    from eval.judge_agreement import cohen_kappa

    # accord parfait -> 1 ; accord = hasard -> 0
    assert cohen_kappa([0, 1, 2, 0], [0, 1, 2, 0]) == pytest.approx(1.0)
    # 10 paires, 2 classes utilisées : a = 5x0 + 5x2 ; b = 4x0, 1x2 | 1x0, 4x2 -> po = 0.8, pe = 0.5 -> kappa = 0.6
    a = [0] * 5 + [2] * 5
    b = [0] * 4 + [2] + [0] + [2] * 4
    assert cohen_kappa(a, b) == pytest.approx(0.6)
