"""When a day begins, and which of its hours have a name."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from cortex.libs.schemas.views import Tick
from cortex.services.presentation.words import Calendar

NIGHT_ENDS = 4
"""A day begins at four in the morning. Working past midnight is still today."""

_LONG_DAY = 14


def day_of(unix_ms: int, calendar: Calendar) -> date:
    return (calendar.moment(unix_ms) - timedelta(hours=NIGHT_ENDS)).date()


def at_hour(day: date, hour: int, calendar: Calendar) -> int:
    """Unix milliseconds of an hour counted from that day's midnight, across DST."""

    beyond, hour = divmod(hour, 24)
    local = datetime.combine(day + timedelta(days=beyond), time(hour), calendar.zone)
    return int(local.timestamp() * 1000)


def next_morning(now: int, calendar: Calendar) -> int:
    """When a day that was ended is over."""

    return at_hour(day_of(now, calendar) + timedelta(days=1), NIGHT_ENDS, calendar)


def named(first: int, last: int) -> list[int]:
    """Every second hour has its name. On a long day it is every fourth, and those are 8, 12
    and 16 wherever the line begins."""

    every = 2 if last - first <= _LONG_DAY else 4
    return [hour for hour in range(first, last + 1) if hour % every == 0]


def ticks(day: date, first: int, last: int, calendar: Calendar) -> tuple[Tick, ...]:
    """The hours with a name, counted from that day's midnight."""

    moments = (at_hour(day, hour, calendar) for hour in named(first, last))
    return tuple(Tick(at=at, label=calendar.hour(at)) for at in moments)
