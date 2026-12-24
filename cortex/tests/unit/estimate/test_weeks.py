"""The usual day: what most of somebody's days have in common, and nothing of which only a few do."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from cortex.services.estimate.weeks import Usual, by_day, day_of, usual

MONDAY = date(2026, 1, 5)


def a_day() -> dict[int, float]:
    """From eight to five."""

    return dict.fromkeys(range(480, 1020, 5), 0.5)


def test_a_day_with_work_has_a_hundred_minutes_that_are_known() -> None:
    for fives, there in ((19, False), (20, True)):
        some = dict.fromkeys(range(540, 540 + 5 * fives, 5), 0.5)
        days = {MONDAY + timedelta(days=n): some for n in range(5)}
        assert bool(usual(days, MONDAY + timedelta(days=5))) is there


def test_every_day_counts_as_much_as_any_other_however_much_is_known_of_it() -> None:
    days = {MONDAY + timedelta(days=n): dict.fromkeys(range(540, 720, 5), 0.8) for n in range(4)}
    little = dict.fromkeys((565, 590, *range(600, 720, 5)), 0.3)
    days[MONDAY + timedelta(days=4)] = little
    assert usual(days, MONDAY + timedelta(days=5)) == [
        Usual(minute, pytest.approx(0.7)) for minute in range(540, 720, 30)
    ]


def test_half_an_hour_that_is_known_on_four_days_is_not_usual_and_today_does_not_count() -> None:
    days = {MONDAY + timedelta(days=n): a_day() for n in range(4)}
    assert usual(days, MONDAY + timedelta(days=4)) == []
    days[MONDAY + timedelta(days=4)] = a_day()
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
