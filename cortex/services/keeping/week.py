"""The quiet hours of a week, and which of them it is now.

They are whole hours of the clock on the wall, wherever the person is. A night belongs to
two days, and what lies on both sides of midnight is one quiet time.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, time, timedelta
from typing import get_args

from cortex.libs.schemas.settings import Weekday
from cortex.link.shared import Pause
from cortex.services.presentation.words import Calendar

logger = logging.getLogger(__name__)

DAYS: tuple[Weekday, ...] = get_args(Weekday)
WHOLE_WEEK = 7 * 24

Span = tuple[int, int]
"""From one hour to another."""
Week = Mapping[Weekday, tuple[Span, ...]]
"""``{"monday": ((9, 11), (18, 24))}``: the spans of each day in order, and apart from each
other. A day that is not mentioned has none."""

_PARTS = ((6, 12), (12, 14), (14, 18), (18, 24))
"""Up to version 0.6 a day had these four, and each was quiet or not."""


def week_of(found: object) -> Week:
    """A week as somebody has written it. What makes no sense in it is left out, and the log
    says how much that was."""

    given = found if isinstance(found, Mapping) else {}
    week: dict[Weekday, tuple[Span, ...]] = {}
    nonsense = sum(name not in DAYS for name in given)
    for day in DAYS:
        hours: set[int] = set()
        spans = given.get(day, ())
        for span in spans if isinstance(spans, list | tuple) else (None,):
            match span:
                case [int(first), int(last)] if 0 <= first < last <= 24:
                    hours |= set(range(first, last))
                case _:
                    nonsense += 1
        if hours:
            week[day] = _spans(hours)
    if nonsense:
        logger.warning("Quiet hours that make no sense were left out: %d", nonsense)
    return week


def week_of_parts(schedule: object) -> Week:
    """What a window up to version 0.6 has kept: for each day four words, ``on`` or not."""

    if not isinstance(schedule, Mapping):
        return {}
    return week_of(
        {
            str(day).lower(): [
                span for span, said in zip(_PARTS, parts, strict=True) if str(said).lower() != "on"
            ]
            for day, parts in schedule.items()
            if isinstance(parts, list) and len(parts) == len(_PARTS)
        }
    )


def quiet_time(week: Week, now: int, calendar: Calendar) -> Pause | None:
    """The quiet hours around ``now``, from their beginning to their end. ``None`` if this is
    none of them. A week that is quiet throughout has no end."""

    here = calendar.moment(now)
    if not _is_quiet(week, here, 0):
        return None
    before = next((n for n in range(WHOLE_WEEK) if not _is_quiet(week, here, -n - 1)), None)
    after = next((n for n in range(WHOLE_WEEK) if not _is_quiet(week, here, n + 1)), None)
    if before is None or after is None:
        return Pause("quiet", 0)
    return Pause("quiet", _hour(here, -before), _hour(here, after + 1))


def _is_quiet(week: Week, here: datetime, later: int) -> bool:
    """So many hours of the clock later. The hours of every day are counted from 0 to 24."""

    days, hour = divmod(here.hour + later, 24)
    spans = week.get(DAYS[(here.weekday() + days) % 7], ())
    return any(first <= hour < last for first, last in spans)


def _hour(here: datetime, later: int) -> int:
    """When that hour of the clock begins, in Unix milliseconds."""

    days, hour = divmod(here.hour + later, 24)
    at = datetime.combine(here.date() + timedelta(days=days), time(hour), here.tzinfo)
    return int(at.timestamp() * 1000)


def _spans(hours: set[int]) -> tuple[Span, ...]:
    """Hours in a row are one span."""

    found: list[Span] = []
    for hour in sorted(hours):
        if found and found[-1][1] == hour:
            found[-1] = found[-1][0], hour + 1
        else:
            found.append((hour, hour + 1))
    return tuple(found)


__all__ = ["DAYS", "Week", "quiet_time", "week_of", "week_of_parts"]
