"""Tests des métriques sur des exemples calculés à la main."""
import math

import pytest

from eval.metrics_retrieval import dcg, mrr, ndcg_at_k, recall_at_k

# Pool noté : a=2, b=1, c=0, d=2, e=0
GRADES = {"a": 2, "b": 1, "c": 0, "d": 2, "e": 0}


def test_dcg_hand_computed() -> None:
    # 3/log2(2) + 1/log2(3) + 0 + 3/log2(5)
    expected = 3 + 1 / math.log2(3) + 3 / math.log2(5)
    assert dcg([3, 1, 0, 3]) == pytest.approx(expected)


def test_ndcg_perfect_ranking_is_one() -> None:
    assert ndcg_at_k(["a", "d", "b", "c", "e"], GRADES, k=5) == pytest.approx(1.0)


def test_ndcg_imperfect_ranking() -> None:
    # classement c, a, b : gains 0, 3, 1 -> DCG = 3/log2(3) + 1/log2(4) = 1.8928 + 0.5
    # idéal a, d, b : gains 3, 3, 1 -> IDCG = 3 + 3/log2(3) + 1/2 = 3 + 1.8928 + 0.5
    dcg_val = 3 / math.log2(3) + 0.5
    ideal = 3 + 3 / math.log2(3) + 0.5
    assert ndcg_at_k(["c", "a", "b"], GRADES, k=3) == pytest.approx(dcg_val / ideal)


def test_ndcg_cutoff_and_unknown_products() -> None:
    # k=1 : seul "a" compte ; idéal@1 = 3 -> 1.0. Un produit inconnu compte 0.
    assert ndcg_at_k(["a", "d"], GRADES, k=1) == pytest.approx(1.0)
    assert ndcg_at_k(["zzz", "a"], GRADES, k=1) == 0.0


def test_ndcg_without_relevant_product_is_zero() -> None:
    assert ndcg_at_k(["c", "e"], {"c": 0, "e": 0}, k=2) == 0.0


def test_mrr() -> None:
    assert mrr(["c", "e", "b", "a"], GRADES) == pytest.approx(1 / 3)  # b (note 1) au rang 3
    assert mrr(["c", "e", "b", "a"], GRADES, min_grade=2) == pytest.approx(1 / 4)  # a au rang 4
    assert mrr(["a"], GRADES) == 1.0
    assert mrr(["c", "e"], GRADES) == 0.0


def test_recall_at_k() -> None:
    # pertinents (note >= 1) : a, b, d -> 3
    assert recall_at_k(["a", "c", "b", "e"], GRADES, k=3) == pytest.approx(2 / 3)
    assert recall_at_k(["a", "c", "b", "d"], GRADES, k=4) == pytest.approx(1.0)
    assert recall_at_k(["a", "d", "b"], GRADES, k=2, min_grade=2) == pytest.approx(1.0)  # pertinents stricts : a, d
    assert recall_at_k(["c"], {"c": 0}, k=1) == 0.0
