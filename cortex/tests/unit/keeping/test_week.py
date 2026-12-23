"""The quiet hours of a week are whole hours, and a night is one time."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from cortex.services.keeping.week import DAYS, Week, quiet_time, week_of, week_of_parts
from cortex.services.presentation.words import Calendar
from cortex.tests.unit.keeping.conftest import HERE, at

ALWAYS = dict.fromkeys(DAYS, ((0, 24),))


# -- as it was written ------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "week"),
    [
        ({"monday": [[9, 11], [18, 24]]}, {"monday": ((9, 11), (18, 24))}),
        ({"monday": ((18, 24), (9, 11))}, {"monday": ((9, 11), (18, 24))}),
        ({"monday": [[9, 11], [11, 12], [10, 14]]}, {"monday": ((9, 14),)}),
        ({"monday": []}, {}),
        ({}, {}),
    ],
)
def test_spans_are_in_order_and_apart_from_each_other(
    written: object, week: Week, caplog: pytest.LogCaptureFixture
) -> None:
    assert week_of(written) == week
    assert caplog.records == []


@pytest.mark.parametrize(
    ("written", "nonsense"),
    [
        ({"monday": [[11, 9]]}, 1),
        ({"monday": [[9, 9]]}, 1),
        ({"monday": [[-1, 5], [20, 25], [1], [1, 2, 3], "9 to 11", None, [9.5, 11]]}, 7),
        ({"monday": "all day"}, 1),
        ({"someday": [[9, 11]]}, 1),
        ({"monday": ["on", "quiet", "quiet", "on"]}, 4),
    ],
)
def test_what_makes_no_sense_is_left_out_and_the_log_says_so_once(
    written: dict[str, object], nonsense: int, caplog: pytest.LogCaptureFixture
) -> None:
    kept = week_of({"tuesday": [[9, 11]], **written})
    assert kept == {"tuesday": ((9, 11),)}
    [line] = caplog.records
    assert line.levelno == logging.WARNING and line.getMessage().endswith(f": {nonsense}")


def test_the_four_parts_of_a_day_become_hours() -> None:
    schedule = {
        "Monday": ["on", "quiet", "off", "on"], "sunday": ["off"] * 4, "tuesday": ["on"] * 4,
        "wednesday": ["off"], "thursday": 3,
    }  # fmt: skip
    assert week_of_parts(schedule) == {"monday": ((12, 18),), "sunday": ((6, 24),)}
    assert week_of_parts(None) == {}


# -- now --------------------------------------------------------------------

# The 22nd is a Tuesday.
WEEK = {"monday": ((18, 24),), "tuesday": ((0, 7), (9, 11), (13, 14), (14, 15)), "friday": ((0, 24),)}


@pytest.mark.parametrize(
    ("now", "since", "until"),
    [
        (at(8, 59), None, None),
        (at(9), at(9), at(11)),
        (at(10, 59), at(9), at(11)),
        (at(11), None, None),
        (at(14, 30), at(13), at(15)),
        # The night belongs to both days.
        (at(17, 59, day=21), None, None),
        (at(23, 30, day=21), at(18, day=21), at(7)),
        (at(3), at(18, day=21), at(7)),
        (at(7), None, None),
        # A whole day.
        (at(12, day=25), at(0, day=25), at(0, day=26)),
        (at(0, day=26), None, None),
    ],
)
def test_it_goes_from_the_first_quiet_hour_to_the_last(
    now: int, since: int | None, until: int | None
) -> None:
    held = quiet_time(WEEK, now, HERE)
    assert (held and held.since, held and held.until) == (since, until)
    assert held is None or held.kind == "quiet"


def test_from_sunday_to_monday_as_well() -> None:
    held = quiet_time({"sunday": ((22, 24),), "monday": ((0, 6),)}, at(23, day=27), HERE)
    assert held is not None and (held.since, held.until) == (at(22, day=27), at(6, day=28))


def test_a_week_that_is_quiet_throughout_has_no_end_and_is_always_the_same() -> None:
    held = quiet_time(ALWAYS, at(9), HERE)
    assert held is not None and held.until is None
    assert quiet_time(ALWAYS, at(15, 30), HERE) == held


def test_six_days_and_most_of_the_seventh_have_an_end() -> None:
    held = quiet_time({**ALWAYS, "monday": ((0, 9), (10, 24))}, at(10, day=21), HERE)
    assert held is not None and (held.since, held.until) == (at(10, day=21), at(9, day=28))


def test_the_hours_are_those_of_where_the_person_is() -> None:
    assert quiet_time(WEEK, at(8, 30), HERE) is None
    assert quiet_time(WEEK, at(8, 30), Calendar(ZoneInfo("Europe/Istanbul"))) is not None


@pytest.mark.parametrize("night", [(3, 29), (10, 25)], ids=["an hour less", "an hour more"])
def test_in_the_night_in_which_the_clocks_change_it_ends_by_the_clock_on_the_wall(
    night: tuple[int, int],
) -> None:
    """The last Sundays of March and October 2026."""

    month, day = night
    week = {"saturday": ((22, 24),), "sunday": ((0, 7),)}

    def moment(hour: int, day: int) -> int:
        return int(datetime(2026, month, day, hour, tzinfo=HERE.zone).timestamp() * 1000)

    for hour in (0, 1, 4, 6):
        held = quiet_time(week, moment(hour, day), HERE)
        assert held is not None
        assert (held.since, held.until) == (moment(22, day - 1), moment(7, day)), hour
