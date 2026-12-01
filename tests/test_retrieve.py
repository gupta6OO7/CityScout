import pytest
from pydantic import ValidationError

from cityscout.plan import OpenAt, QueryPlan
from cityscout.retrieve import rrf, tsquery


def test_rrf_sums_reciprocal_ranks():
    s = rrf([["a", "b", "c"], ["b", "d"]], k=60)
    assert s["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert s["a"] == pytest.approx(1 / 61)
    assert s["d"] == pytest.approx(1 / 62)
    assert sorted(s, key=lambda p: -s[p]) == ["b", "a", "d", "c"]


def test_rrf_empty_ranking():
    assert rrf([[], ["x"]]) == {"x": 1 / 61}


@pytest.mark.parametrize("day,time,bit", [
    ("Mo", "00:00", 0),
    ("Mo", "00:14", 0),
    ("Mo", "00:15", 1),
    ("Mo", "10:30", 42),
    ("Su", "10:30", 6 * 96 + 42),    # same index sql/checks.sql uses
    ("Su", "23:59", 671),
])
def test_open_at_bit(day, time, bit):
    assert OpenAt(day=day, time=time).bit() == bit


@pytest.mark.parametrize("time", ["24:00", "9:30", "10:60", "1030"])
def test_open_at_rejects_bad_time(time):
    with pytest.raises(ValidationError):
        OpenAt(day="Mo", time=time)


def test_plan_where_is_area_or_near():
    assert QueryPlan.model_validate({"where": {"area": "Mitte"}}).where.area == "Mitte"
    assert QueryPlan.model_validate({"where": {"near": "Kotti"}}).where.radius_m == 800
    with pytest.raises(ValidationError):
        QueryPlan.model_validate({"where": {"area": "Mitte"}, "must_have": ["parking"]})


def test_tsquery_or_of_prefixes():
    assert tsquery("Bánh mì!") == "bánh:* | mì:*"
    assert tsquery("  ") is None
