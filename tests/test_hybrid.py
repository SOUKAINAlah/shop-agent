"""Tests de la fusion RRF sur des listes jouets."""
import pytest

from shopagent.search.hybrid import reciprocal_rank_fusion


def test_single_list_keeps_order():
    fused = reciprocal_rank_fusion([["a", "b", "c"]])
    assert [p for p, _ in fused] == ["a", "b", "c"]


def test_scores_use_k_and_rank():
    fused = dict(reciprocal_rank_fusion([["a", "b"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 62)


def test_item_in_both_lists_wins():
    # "b" est 2e partout ; "a" et "c" ne sont 1ers que dans une seule liste
    fused = reciprocal_rank_fusion([["a", "b"], ["c", "b"]])
    assert fused[0][0] == "b"
    assert fused[0][1] == pytest.approx(2 / 62)


def test_union_of_items_and_no_duplicates():
    fused = reciprocal_rank_fusion([["a", "b"], ["c", "a"]])
    assert sorted(p for p, _ in fused) == ["a", "b", "c"]


def test_tie_is_deterministic_first_seen_first():
    fused = reciprocal_rank_fusion([["a"], ["b"]])
    assert [p for p, _ in fused] == ["a", "b"]


def test_empty_inputs():
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[], []]) == []
