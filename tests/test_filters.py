"""Tests de SearchFilters (clause Chroma et masque pandas)."""
import pandas as pd
import pytest
from pydantic import ValidationError

from shopagent.search.filters import SearchFilters

DF = pd.DataFrame(
    {"price": [5.0, 20.0, 50.0, 120.0], "category": ["Golf", "Yoga", "Golf", "Yoga"]}
)


def test_empty_filters():
    f = SearchFilters()
    assert f.is_empty()
    assert f.to_chroma_where() is None
    assert f.mask(DF).all()


def test_single_clause_has_no_and():
    assert SearchFilters(max_price=50).to_chroma_where() == {"price": {"$lte": 50}}
    assert SearchFilters(category="Yoga").to_chroma_where() == {"category": {"$eq": "Yoga"}}


def test_combined_clauses():
    where = SearchFilters(min_price=10, max_price=100, category="Golf").to_chroma_where()
    assert where == {
        "$and": [
            {"price": {"$gte": 10}},
            {"price": {"$lte": 100}},
            {"category": {"$eq": "Golf"}},
        ]
    }


def test_mask_price_range_inclusive():
    assert SearchFilters(min_price=20, max_price=50).mask(DF).tolist() == [False, True, True, False]


def test_mask_category_and_price():
    assert SearchFilters(category="Yoga", max_price=50).mask(DF).tolist() == [False, True, False, False]


def test_min_greater_than_max_is_rejected():
    with pytest.raises(ValidationError):
        SearchFilters(min_price=100, max_price=10)
