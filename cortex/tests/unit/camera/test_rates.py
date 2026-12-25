"""When a sentence about the pulse before and after is true."""

from __future__ import annotations

import random

import pytest

from cortex.services.camera.answers import Nothing, Value
from cortex.services.camera.rates import Rates, borne_out

NEITHER = Nothing("not sure"), Nothing("not sure")


def rates(*readings: tuple[float, float, float | None]) -> Rates:
    all_ = Rates()
    for begin, end, rate in readings:
        all_.add(begin, end, Nothing("not sure") if rate is None else Value(rate, 0.95))
    return all_


def test_it_is_the_first_that_was_sure_and_the_last() -> None:
    said = rates((0, 40, None), (10, 70, 76.0), (60, 120, 74.0), (100, 160, 70.0), (110, 170, None))
    assert said.before_and_after() == (Value(76.0, 0.95), Value(70.0, 0.95))
    assert said.last == Value(70.0, 0.95)


def test_two_that_have_looked_at_the_same_seconds_are_one() -> None:
    said = rates((0, 40, 76.0), (0, 50, 75.0), (0, 60, 74.0))
    assert said.before_and_after() == NEITHER
    assert said.last is None  # and nobody is told it meanwhile


def test_one_that_no_other_bears_out_is_left_out() -> None:
    """Whoever can hardly be read gets a sure value now and then, and it may be wrong."""

    said = rates((0, 60, 120.0), (60, 120, 72.0), (120, 180, 70.0))
    assert said.before_and_after() == (Value(72.0, 0.95), Value(70.0, 0.95))
    assert rates((0, 60, 120.0), (60, 120, 72.0)).before_and_after() == NEITHER


def test_where_few_readings_are_sure_those_that_agree_are_chance() -> None:
    """A quarter of them is too few, a third is enough."""

    seldom = [(10.0 * k, 10.0 * k + 60, 72.0 if k % 4 == 0 else None) for k in range(20)]
    often = [(10.0 * k, 10.0 * k + 60, 72.0 if k % 3 == 0 else None) for k in range(20)]
    assert rates(*seldom).before_and_after() == NEITHER
    assert rates(*often).before_and_after() == (Value(72.0, 0.95), Value(72.0, 0.95))


def test_both_are_there_or_neither() -> None:
    assert rates((0, 60, 72.0), (30, 90, 71.0)).before_and_after() == NEITHER
    assert rates((0, 60, 72.0), (30, 90, 71.0), (60, 120, 73.0)).before_and_after() == (
        Value(72.0, 0.95), Value(73.0, 0.95)
    )
    assert rates().before_and_after() == NEITHER
    assert rates().last is None


@pytest.mark.parametrize("seed", range(20))
def test_whatever_comes_the_two_have_no_second_in_common(seed: int) -> None:
    rng = random.Random(seed)
    all_ = Rates()
    ends: dict[Value, tuple[float, float]] = {}
    for end in range(40, 330, 10):
        value = Value(rng.uniform(55, 95), rng.uniform(0.8, 1.0))
        ends[value] = max(0.0, end - 60.0), float(end)
        all_.add(*ends[value], value if rng.random() < 0.4 else Nothing("not sure"))
        before, after = all_.before_and_after()
        assert isinstance(before, Value) == isinstance(after, Value)
        if isinstance(before, Value) and isinstance(after, Value):
            assert ends[before][1] <= ends[after][0]


def test_a_look_is_borne_out_by_a_rate_that_is_near() -> None:
    assert borne_out(Value(70.0, 0.9), [120.0, 84.0])
    assert not borne_out(Value(70.0, 0.9), [120.0, 50.0])
    assert not borne_out(Value(70.0, 0.9), [])
    assert not borne_out(Nothing("not sure"), [70.0])
