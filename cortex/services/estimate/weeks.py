"""What somebody's days have in common: how undivided each half hour of them usually is.

It is asked of the last twenty days with work. Time that went to mail, films or games is no work,
and whoever asks leaves it out before.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta, tzinfo
from statistics import fmean
from typing import NamedTuple

FIVE = 5
"""Minutes that one value stands for."""
NIGHT_ENDS = 4
"""Whoever works past midnight is still at the same day."""

DAYS = 20
KNOWN = 5
"""Half an hour is usual from so many days on."""
WORKED = 100
"""Minutes that have to be known, and it was a day with work."""


class Usual(NamedTuple):
    """Half an hour of the day, and how undivided it usually is."""

    minute: int
    """After midnight. It begins then."""
    undivided: float


Day = Mapping[int, float]
"""How undivided it was, by the minute of the day."""


def by_day(fives: Iterable[tuple[int, float]], zone: tzinfo) -> dict[date, dict[int, float]]:
    """The values by day and minute, as clocks in this zone showed them."""

    days: dict[date, dict[int, float]] = {}
    for at_ms, value in fives:
        moment = _moment(at_ms, zone)
        days.setdefault(_day(moment), {})[moment.hour * 60 + moment.minute] = value
    return days


def day_of(at_ms: int, zone: tzinfo) -> date:
    return _day(_moment(at_ms, zone))


def _moment(at_ms: int, zone: tzinfo) -> datetime:
    return datetime.fromtimestamp(at_ms / 1000, zone).replace(tzinfo=None)


def _day(moment: datetime) -> date:
    return (moment - timedelta(hours=NIGHT_ENDS)).date()


def _at_work(days: Mapping[date, Day], until: date) -> list[Day]:
    """The last twenty days with work before this one."""

    enough = (day for day in sorted(days) if FIVE * len(days[day]) >= WORKED)
    return [days[day] for day in enough if day < until][-DAYS:]


def usual(days: Mapping[date, Day], today: date) -> list[Usual]:
    """Every half hour that is known on five days, from the morning until the next. Today does
    not count yet. Each day counts as much as any other."""

    halves: dict[int, list[float]] = {}
    for day in _at_work(days, today):
        of_day: dict[int, list[float]] = {}
        for minute, value in day.items():
            of_day.setdefault(minute // 30 * 30, []).append(value)
        for minute, values in of_day.items():
            halves.setdefault(minute, []).append(fmean(values))
    return [
        Usual(minute, fmean(halves[minute]))
        for minute in sorted(halves, key=lambda minute: (minute - 60 * NIGHT_ENDS) % (24 * 60))
        if len(halves[minute]) >= KNOWN
    ]
