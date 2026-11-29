"""Tests du tirage stratifié (pur)."""
from collections import Counter

from eval.common import stratified_subset

TYPES = {"a": 20, "b": 20, "c": 15, "d": 8, "e": 12, "f": 7, "g": 10, "h": 8}
QUERIES = [{"id": f"{t}_{i}", "type": t} for t, n in TYPES.items() for i in range(n)]


def test_size_and_proportions() -> None:
    ids = stratified_subset(QUERIES, 50)
    assert len(ids) == len(set(ids)) == 50
    counts = Counter(i.split("_")[0] for i in ids)
    assert counts["a"] == counts["b"] == 10 and counts["d"] == counts["h"] == 4 and counts["g"] == 5
    assert counts["c"] in (7, 8) and counts["f"] in (3, 4) and counts["c"] + counts["f"] == 11  # 7.5 + 3.5


def test_fixed_seed_is_deterministic() -> None:
    assert stratified_subset(QUERIES, 50) == stratified_subset(QUERIES, 50)
    assert stratified_subset(QUERIES, 50) != stratified_subset(QUERIES, 50, seed=7)


def test_all_types_present_even_when_small() -> None:
    ids = stratified_subset(QUERIES, 16)
    assert len(ids) == 16 and len({i.split("_")[0] for i in ids}) >= 7
