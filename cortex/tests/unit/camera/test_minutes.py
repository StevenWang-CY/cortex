"""What many readings say together of one stretch of five minutes, and what is heard of each."""

from __future__ import annotations

import random

import numpy as np
import pytest

from cortex.services.camera.answers import Value
from cortex.services.camera.minutes import ENOUGH, of_five
from cortex.services.camera.pulse import RATES
from cortex.services.camera.reading import pulse_at_work, rate_of_pulse
from cortex.tests.unit.camera.signals import beats, head, noise, skin, times, trace, wall

MINUTE = times(60)
WANDER = noise((len(MINUTE),), seed=5)
"""How a head moves that keeps to no rate."""


def camps(*each: tuple[int, float], sure: float = 0.9) -> list[Value]:
    """So many readings at each of these rates."""

    return [Value(rate, sure) for many, rate in each for _ in range(many)]


def around(rate: float, many: int, *, sure: float, seed: int = 0) -> list[Value]:
    """Readings of one heart, which are never quite the same."""

    chance = random.Random(seed)
    return [Value(rate + chance.uniform(-2, 2), sure) for _ in range(many)]


def test_nothing_was_read_and_nothing_is_said() -> None:
    assert of_five([]) is None


@pytest.mark.parametrize(("sure", "few", "enough"), [(0.95, 8, 14), (0.6, 11, 19), (0.4, 14, 24)])
def test_readings_that_agree_tell_when_there_are_enough_of_them(
    sure: float, few: int, enough: int
) -> None:
    """None of the last ones would be told by itself. The less sure they are, the more it takes."""

    for seed in range(5):
        assert of_five(around(72, few, sure=sure, seed=seed)) is None
        said = of_five(around(72, enough, sure=sure, seed=seed))
        assert said is not None and said.value == pytest.approx(72, abs=1.5)


def test_a_few_that_are_certain_of_themselves_are_too_few() -> None:
    """One that is wrong may be as sure as any."""

    assert of_five(camps((8, 72.0), sure=1.0)) is None


@pytest.mark.parametrize("stray", [44.0, 95.0, 150.0, 178.0])
def test_a_stray_one_moves_the_rate_by_less_than_a_beat(stray: float) -> None:
    """However certain it is of itself."""

    rest = around(72, 20, sure=0.7)
    without, with_it = of_five(rest), of_five([*rest, Value(stray, 1.0)])
    assert without is not None and with_it is not None
    assert abs(with_it.value - without.value) < 1


def test_two_camps_of_which_one_is_only_a_little_larger_say_nothing() -> None:
    assert of_five(camps((12, 70.0), (8, 90.0))) is None
    assert of_five(camps((12, 90.0), (8, 70.0))) is None


@pytest.mark.parametrize("many", [8, 12, 15])
@pytest.mark.parametrize(
    "rates", [(70.0, 90.0), (62.0, 95.0, 124.0), (70.0, 150.0), (48.0, 80.0), (75.0, 175.0)]
)
def test_equal_camps_say_nothing_also_if_one_is_at_a_rare_rate(
    many: int, rates: tuple[float, ...]
) -> None:
    """Neither for being rare, nor for being usual."""

    assert of_five(camps(*((many, rate) for rate in rates))) is None


@pytest.mark.parametrize(("most", "rest"), [(70.0, 95.0), (70.0, 150.0), (95.0, 70.0), (110.0, 70.0)])
def test_twice_as_many_are_believed(most: float, rest: float) -> None:
    said = of_five(camps((16, most), (8, rest)))
    assert said is not None and said.value == pytest.approx(most, abs=1)


def test_the_smaller_camp_is_never_told() -> None:
    for most in range(45, 180, 15):
        for rest in range(45, 180, 15):
            said = of_five(camps((16, most), (8, rest)))
            assert said is None or abs(said.value - most) < abs(said.value - rest) or most == rest


@pytest.mark.parametrize("rate", [44.0, 48.0, 150.0, 172.0, 178.0])
def test_a_heart_near_either_end_is_told_if_all_say_so(rate: float) -> None:
    said = of_five(around(rate, 24, sure=0.8))
    assert said is not None and said.value == pytest.approx(rate, abs=3)


def test_readings_that_say_something_else_every_time_say_nothing() -> None:
    """As they do of a face in which there is no pulse to be seen. Those that follow one another
    share most of their seconds, so they come in fives. By chance two of the fives agree now and
    then, which is one slot in twenty-five."""

    chance, told = random.Random(7), 0
    for _ in range(300):
        rates = [min(max(chance.gauss(80, 18), 43), 179) for _ in range(5)]
        some = camps(*((5, rate) for rate in rates), sure=chance.uniform(0.3, 0.7))
        told += of_five(some) is not None
    assert told <= 18


def test_whatever_is_read_the_answer_is_a_rate_and_no_more_than_certain() -> None:
    chance = random.Random(3)
    for _ in range(300):
        middle = chance.uniform(42, 180)
        some = [
            Value(min(max(chance.gauss(middle, 6), RATES[0]), RATES[-1]), chance.random())
            for _ in range(chance.randint(1, 60))
        ]
        said = of_five(some)
        assert said is None or (RATES[0] <= said.value <= RATES[-1] and ENOUGH <= said.sure <= 1)


def test_it_makes_no_difference_in_which_order_they_came() -> None:
    some = [*around(72, 22, sure=0.7), *around(95, 4, sure=0.9, seed=1)]
    said, turned = of_five(some), of_five(some[::-1])
    assert said is not None and turned is not None
    assert (said.value, said.sure) == pytest.approx((turned.value, turned.sure))


# -- what is heard of one minute ---------------------------------------------------------------


def test_a_head_that_moves_is_heard_though_nobody_is_told() -> None:
    """The same colours are told of a head that is still. For five minutes both count."""

    seen, both = MINUTE[::2], 0
    for seed in range(12):
        cells = skin(MINUTE, beats(MINUTE, 66, seed=seed, drift=4.0), swing=0.0006, seed=seed)
        still, sure = pulse_at_work(trace(MINUTE, cells, head(seen)))
        if sure is None or sure.sure >= 0.9:
            continue
        both += 1
        assert still == sure
        assert pulse_at_work(trace(MINUTE, cells, head(seen, nod=6 * WANDER[::2]))) == (still, None)
    assert both


def test_what_is_told_of_a_minute_is_what_a_look_would_tell() -> None:
    clear = trace(MINUTE, skin(MINUTE, beats(MINUTE, 72, seed=1, drift=4.0), seed=1))
    heard, sure = pulse_at_work(clear)
    assert heard is not None and heard == sure == rate_of_pulse(clear)


def test_a_rhythm_that_no_heart_has_is_not_even_heard() -> None:
    """Put together, twenty-five of them would be sure of it."""

    seen, beat = MINUTE[::2], beats(MINUTE, 80, seed=3, drift=4.0)
    cells = skin(MINUTE, beat, seed=3)
    on_the_wall = trace(MINUTE, cells, beside=wall(MINUTE, beat, seed=3))
    nodding = trace(MINUTE, cells, head(seen, nod=8 * beat[::2]))
    machine = trace(MINUTE, skin(MINUTE, np.sin(2 * np.pi * 75 / 60 * MINUTE)))
    for each in (on_the_wall, nodding, machine):
        assert pulse_at_work(each) == (None, None)


def test_less_than_forty_seconds_are_not_heard() -> None:
    short = times(35)
    heart = beats(short, 72, seed=1, drift=4.0)
    assert pulse_at_work(trace(short, skin(short, heart, seed=1))) == (None, None)
