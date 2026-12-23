"""The deepest two hours: silent if there are none, and hardly ever wrong if there are.

The months are made up. Their five minutes are spread, and hang together, as those of the real
work in ``research/focus-and-strain/numbers.json``, or much more than those. But all of their days
are full ones, from nine to half past five. How often it finds something holds for such days:
whoever works for shorter, or with many gaps, never has enough of the same two hours.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, date, datetime, timedelta
from math import sqrt
from pathlib import Path
from statistics import NormalDist, correlation, mean, pstdev
from zoneinfo import ZoneInfo

import pytest

from cortex.services.estimate.weeks import (
    Finding,
    Usual,
    _beaten,
    by_day,
    day_of,
    deeper,
    deepest,
    find,
    usual,
)

MONDAY = date(2026, 1, 5)
MEASURED = json.loads(
    (Path(__file__).parents[4] / "research/focus-and-strain/numbers.json").read_text("utf-8")
)["undivided"]["fives"]
REAL = {"lasts": 0.55, "days": 0.28}
"""How long the slow half of the noise lasts, and how far whole days lie apart."""
WORSE = {"lasts": 0.93, "days": 0.45}


def value(place: float) -> float:
    """How undivided five minutes are, from their place among all of them."""

    at = (0.0, 0.1, 0.25, 0.5, 0.73, 1.0)
    values = (0.16, 0.28, 0.36, 0.5, 0.96, 0.96)
    if place > 0.73:
        return 1.0
    after = next(i for i, limit in enumerate(at) if place <= limit and i)
    share = (place - at[after - 1]) / (at[after] - at[after - 1])
    return values[after - 1] + share * (values[after] - values[after - 1])


def working_day(dice: random.Random, more: float, lasts: float, days: float) -> dict[int, float]:
    """From about nine to about half past five. ``more`` lifts the time from nine to eleven."""

    good, slow, noise = dice.gauss(0, days), dice.gauss(0, 1), sqrt((1 - days**2) / 2)
    begin, end, lunch = dice.gauss(540, 35), dice.gauss(1050, 55), dice.gauss(750, 20)
    day = {}
    for minute in range(420, 1320, 5):
        slow = lasts * slow + sqrt(1 - lasts**2) * dice.gauss(0, 1)
        place = good + noise * slow + noise * dice.gauss(0, 1)
        if begin <= minute < end and not lunch <= minute < lunch + 50:
            lift = more if 540 <= minute < 660 else 0.0
            day[minute] = value(NormalDist().cdf(place + lift))
    return day


def months(dice: random.Random, more: float, how: dict[str, float]) -> dict[date, dict[int, float]]:
    return {
        MONDAY + timedelta(days=7 * week + day): working_day(dice, more, **how)
        for week in range(8)
        for day in range(5)
    }


def test_the_months_are_made_up_like_real_work() -> None:
    dice = random.Random(3)
    days = [working_day(dice, 0.0, **REAL) for _ in range(400)]
    values = [one for day in days for one in day.values()]
    pairs = [(day[at], day[at + 5]) for day in days for at in day if at + 5 in day]
    assert pstdev(values) == pytest.approx(MEASURED["spread"], abs=0.03)
    assert correlation(*zip(*pairs, strict=True)) >= MEASURED["one goes with the next"]
    alone = mean(one > 0.999 for one in values)
    assert alone == pytest.approx(MEASURED["exactly one thing"], abs=0.03)


@pytest.mark.parametrize("how", [REAL, WORSE], ids=["like real work", "worse"])
def test_where_there_is_nothing_it_speaks_in_one_month_of_twenty_at_most(how) -> None:
    dice, spoke = random.Random(11), 0
    for _ in range(60):
        days = months(dice, 0.0, how)
        spoke += any(find(days, MONDAY + timedelta(weeks=week)) for week in (5, 6, 7, 8))
    assert spoke <= 3


def test_it_finds_a_real_difference_in_95_of_100() -> None:
    dice = random.Random(12)
    more = 0.56
    with_it, without = (
        [one for _ in range(300) for at, one in working_day(dice, lift, **REAL).items()
         if 540 <= at < 660]
        for lift in (more, 0.0)
    )
    assert mean(with_it) - mean(without) == pytest.approx(0.16, abs=0.01)
    # On the first Monday on which it can be known at all.
    found = [find(months(dice, more, REAL), MONDAY + timedelta(weeks=5)) for _ in range(100)]
    assert sum(one is not None and abs(one.first - 9) <= 1 for one in found) >= 95
    assert sum(one is not None and one.first == 9 for one in found) >= 90
    assert all(one.on <= one.of <= 20 for one in found if one)


# -- the rules ------------------------------------------------------------------------


def clear_day(first: int = 9) -> dict[int, float]:
    return {
        at: 0.9 if first * 60 <= at < (first + 2) * 60 else 0.5 for at in range(480, 1020, 5)
    }


def test_it_takes_two_mondays_in_a_row() -> None:
    days = {MONDAY + timedelta(days=n): clear_day() for n in range(12)}
    # Ten days are there on the second Monday, and only then.
    second = MONDAY + timedelta(weeks=2)
    assert deepest(list(days.values())) == Finding(9, 11, 12, 12)
    assert find(days, second) is None
    assert find(days, second + timedelta(days=6)) is None
    assert find(days, second + timedelta(weeks=1)) == Finding(9, 11, 12, 12)


def test_the_first_of_them_is_asked_of_every_day_before_it() -> None:
    days = {MONDAY + timedelta(days=n): clear_day() for n in range(4, 14)}
    assert find(days, MONDAY + timedelta(weeks=3)) == Finding(9, 11, 10, 10)
    del days[MONDAY + timedelta(days=13)]
    assert find(days, MONDAY + timedelta(weeks=3)) is None


def test_it_says_nothing_new_before_the_next_monday() -> None:
    days = {MONDAY + timedelta(days=n): clear_day() for n in range(28)}
    said = find(days, MONDAY + timedelta(weeks=4))
    days |= {MONDAY + timedelta(weeks=4, days=n): clear_day(14) for n in range(6)}
    assert find(days, MONDAY + timedelta(weeks=4, days=6)) == said == Finding(9, 11, 20, 20)


def test_other_hours_on_the_second_monday_are_no_finding() -> None:
    def day(morning: float, afternoon: float) -> dict[int, float]:
        return {
            at: morning if 540 <= at < 660 else afternoon if 840 <= at < 960 else 0.4
            for at in clear_day()
        }

    days = {
        MONDAY + timedelta(days=n): day(0.95, 0.85) if n < 21 else day(0.6, 1.0) for n in range(35)
    }
    seen = [deepest([days[day] for day in sorted(days)][:until][-20:]) for until in (21, 28, 35)]
    assert seen == [Finding(first, first + 2, 20, 20) for first in (9, 14, 14)]
    assert find(days, MONDAY + timedelta(weeks=3)) == Finding(9, 11, 20, 20)
    assert find(days, MONDAY + timedelta(weeks=4)) is None
    assert find(days, MONDAY + timedelta(weeks=5)) == Finding(14, 16, 20, 20)


def test_how_much_deeper_two_hours_were_is_against_the_rest_of_that_day() -> None:
    day = dict.fromkeys(range(480, 540, 5), 0.2) | dict.fromkeys(range(540, 660, 5), 0.8)
    day |= dict.fromkeys(range(660, 720, 5), 0.4)
    assert deeper(day, 9) == pytest.approx(0.8 - 0.3)
    assert deeper(day, 8) == pytest.approx(0.5 - 0.6)


def test_days_on_which_hardly_anything_is_known_are_no_days_with_work() -> None:
    days = {MONDAY + timedelta(days=n): clear_day() for n in range(28)}
    days |= {MONDAY + timedelta(days=28 + n): {600: 0.5, 605: 0.5} for n in range(21)}
    assert find(days, MONDAY + timedelta(weeks=7)) == Finding(9, 11, 20, 20)


def test_a_day_with_work_has_a_hundred_minutes_that_are_known() -> None:
    for fives, there in ((19, False), (20, True)):
        some = dict.fromkeys(range(540, 540 + 5 * fives, 5), 0.5)
        days = {MONDAY + timedelta(days=n): some for n in range(5)}
        assert bool(usual(days, MONDAY + timedelta(days=5))) is there


def test_forty_minutes_in_the_two_hours_and_an_hour_elsewhere() -> None:
    afternoon = dict.fromkeys(range(780, 840, 5), 0.5)
    morning = dict.fromkeys(range(540, 580, 5), 0.9)
    assert deepest([morning | afternoon] * 20) is not None
    for missing in (540, 780):
        day = morning | afternoon
        del day[missing]
        assert deepest([day] * 20) is None


@pytest.mark.parametrize("first", [5, 6, 20, 21])
def test_it_looks_from_six_in_the_morning_until_ten_at_night(first: int) -> None:
    day = {at: 0.9 if first * 60 <= at < first * 60 + 120 else 0.5 for at in range(240, 1440, 5)}
    found = deepest([day] * 20)
    if 6 <= first <= 20:
        assert found == Finding(first, first + 2, 20, 20)
    else:
        assert found is not None and found.first in (6, 20)


def test_a_small_difference_is_not_worth_a_word() -> None:
    assert deepest([{at: 0.57 if 540 <= at < 660 else 0.5 for at in clear_day()}] * 20) is None


def test_seven_of_ten_days_have_to_agree() -> None:
    other = {at: 1.4 - value for at, value in clear_day().items()}
    strong = {at: 1.0 if 540 <= at < 660 else 0.2 for at in clear_day()}
    assert deepest([strong] * 14 + [other] * 6) == Finding(9, 11, 14, 20)
    assert deepest([strong] * 13 + [other] * 7) is None
    even = dict.fromkeys(clear_day(), 0.5)
    assert deepest([strong] * 14 + [even] * 6) == Finding(9, 11, 14, 20)
    assert deepest([strong] * 13 + [even] * 7) is None


def test_two_hours_that_are_always_like_the_rest_of_the_day_say_nothing() -> None:
    hours = (9, 0.75), (11, 0.25), (13, 0.5)
    day = {60 * hour + at: value for hour, value in hours for at in range(0, 120, 5)}
    assert deeper(day, 13) == 0 and deeper(day, 9) == 0.375
    assert deepest([day] * 20) == Finding(9, 11, 20, 20)


def test_what_chance_brings_as_often_is_no_finding() -> None:
    up = {at: 0.8 if 540 <= at < 660 else 0.5 for at in clear_day()}
    down = {at: 0.15 if 540 <= at < 660 else 0.5 for at in clear_day()}
    # A tenth more on average, and on seven of ten days, but on three it was far less.
    assert deepest([up] * 7 + [down] * 3) is None
    assert deepest([up] * 7 + [clear_day(20)] * 3) == Finding(9, 11, 7, 10)


def test_once_in_fifty_is_the_most_that_chance_may_bring() -> None:
    up = {at: 0.8 if 540 <= at < 660 else 0.5 for at in clear_day()}
    down = {at: 0.3 if 540 <= at < 660 else 0.5 for at in clear_day()}
    # Deeper by far enough on nine days of twelve. But as much comes by chance once in thirty.
    assert deepest([up] * 9 + [down] * 3) is None
    assert deepest([up] * 10 + [down] * 2) == Finding(9, 11, 10, 12)


def test_the_same_days_always_give_the_same_answer() -> None:
    dice = random.Random(7)
    days = [tuple(dice.gauss(0.1, 0.3) for _ in range(5)) for _ in range(12)]
    assert {_beaten(days, 0.5) for _ in range(5)} == {_beaten(days, 0.5)}
    assert _beaten(days, 1e9) == pytest.approx(1 / 2001)


# -- the usual day --------------------------------------------------------------------


def test_every_day_counts_as_much_as_any_other_however_much_is_known_of_it() -> None:
    days = {MONDAY + timedelta(days=n): dict.fromkeys(range(540, 720, 5), 0.8) for n in range(4)}
    little = dict.fromkeys((565, 590, *range(600, 720, 5)), 0.3)
    days[MONDAY + timedelta(days=4)] = little
    assert usual(days, MONDAY + timedelta(days=5)) == [
        Usual(minute, pytest.approx(0.7)) for minute in range(540, 720, 30)
    ]


def test_half_an_hour_that_is_known_on_four_days_is_not_usual_and_today_does_not_count() -> None:
    days = {MONDAY + timedelta(days=n): clear_day() for n in range(4)}
    assert usual(days, MONDAY + timedelta(days=4)) == []
    days[MONDAY + timedelta(days=4)] = clear_day()
    assert usual(days, MONDAY + timedelta(days=4)) == []
    assert [half.minute for half in usual(days, MONDAY + timedelta(days=5))] == [*range(480, 1020, 30)]


def test_it_is_usual_only_of_the_last_twenty_days_with_work() -> None:
    days = {MONDAY + timedelta(days=n): dict.fromkeys(range(540, 720, 5), 0.2) for n in range(9)}
    days |= {MONDAY + timedelta(days=n): dict.fromkeys(range(540, 720, 5), 0.9) for n in range(9, 29)}
    days |= {MONDAY + timedelta(days=n): {600: 0.1} for n in range(29, 60)}
    for known in (days, dict(reversed(days.items()))):
        found = usual(known, MONDAY + timedelta(days=60))
        assert found == [Usual(minute, pytest.approx(0.9)) for minute in range(540, 720, 30)]


def test_the_night_belongs_to_the_day_before_it() -> None:
    late = dict.fromkeys([*range(1290, 1440, 5), *range(0, 120, 5), *range(240, 270, 5)], 0.5)
    days = {MONDAY + timedelta(days=n): late for n in range(5)}
    assert [half.minute for half in usual(days, MONDAY + timedelta(days=5))] == [
        240, 1290, 1320, 1350, 1380, 1410, 0, 30, 60, 90,
    ]


# -- days and hours -------------------------------------------------------------------


def ms(*when: int, zone: ZoneInfo) -> int:
    return int(datetime(*when, tzinfo=zone).timestamp() * 1000)  # type: ignore[arg-type]


def test_hours_are_those_of_the_clock_on_the_wall_in_summer_and_in_winter() -> None:
    zone = ZoneInfo("Europe/Berlin")
    fives = [(ms(2026, 3, day, 9, 30, zone=zone), 0.5) for day in (27, 30)]
    assert fives[1][0] - fives[0][0] == 71 * 3_600_000
    assert by_day(fives, zone) == {
        date(2026, 3, 27): {570: 0.5}, date(2026, 3, 30): {570: 0.5},
    }


def test_whoever_works_past_midnight_is_still_at_the_same_day() -> None:
    late = [(ms(2026, 1, 6, hour, 55, zone=ZoneInfo("UTC")), 0.5) for hour in (1, 3, 4)]
    assert by_day(late, UTC) == {
        date(2026, 1, 5): {115: 0.5, 235: 0.5}, date(2026, 1, 6): {295: 0.5},
    }
    assert day_of(late[0][0], UTC) == date(2026, 1, 5)
