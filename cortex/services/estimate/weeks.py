"""What somebody's days have in common.

How undivided each half hour of them usually is. And in which two hours of the day somebody
is deepest, if that can be said at all: it is asked anew every Monday, and only what is true
on two Mondays in a row is told. Whoever always names the best two hours is always wrong
about somebody who has none. So for most people it stays silent.

Both are asked of the last twenty days with work. Time that went to mail, films or games is no
work, and whoever asks leaves it out before.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from math import hypot
from operator import add, sub
from random import Random
from statistics import fmean
from typing import NamedTuple

FIVE = 5
"""Minutes that one value stands for."""
NIGHT_ENDS = 4
"""Whoever works past midnight is still at the same day."""
BLOCKS = tuple(range(6, 21))
"""The hours at which two of them may begin."""

DAYS = 20
KNOWN = 5
"""Half an hour is usual from so many days on."""

AT_LEAST = 10
"""So many of the days need to have both: forty minutes in the two hours, and an hour elsewhere."""
HERE, ELSEWHERE = 40, 60
MORE = 0.08
"""By so much the two hours have to be deeper than the rest of the same day, on average."""
MOST = 0.7
"""And on so many of the days."""
CHANCE = 0.02
THROWS = 2_000


@dataclass(frozen=True, slots=True)
class Finding:
    """"Nine to eleven has been your deepest time. On eleven of the last thirteen days."""

    first: int
    last: int
    on: int
    of: int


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

    enough = (day for day in sorted(days) if FIVE * len(days[day]) >= HERE + ELSEWHERE)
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


def find(days: Mapping[date, Day], today: date) -> Finding | None:
    """What was found last Monday, if the Monday before found the same two hours."""

    monday = today - timedelta(days=today.weekday())
    now = deepest(_at_work(days, monday))
    before = deepest(_at_work(days, monday - timedelta(days=7)))
    return now if now and before and now.first == before.first else None


def deepest(days: Sequence[Day]) -> Finding | None:
    """The two hours that are the furthest above the rest of the day, if chance does not bring
    as much.

    Each day is compared with itself only, so good days and bad ones do not matter. If there
    is nothing to find, a day might as well have come out the other way round. So whole days
    are turned round at random, and these hours have to beat the best that comes of that
    anywhere in the day.
    """

    table = {hour: [deeper(day, hour) for day in days] for hour in BLOCKS}
    known = {hour: [more for more in row if more is not None] for hour, row in table.items()}
    known = {hour: row for hour, row in known.items() if len(row) >= AT_LEAST and any(row)}
    if not known:
        return None
    best = max(known, key=lambda hour: fmean(known[hour]))
    seen = known[best]
    on = sum(more > 0 for more in seen)
    if fmean(seen) < MORE or on < MOST * len(seen):
        return None
    # In units of how far they lie from zero, or hours that differ more from day to day would
    # seem to have more to say.
    rows = [[(more or 0.0) / hypot(*known[hour]) for more in table[hour]] for hour in known]
    if _beaten(list(zip(*rows, strict=True)), sum(seen) / hypot(*seen)) >= CHANCE:
        return None
    return Finding(best, best + 2, on, len(seen))


def deeper(day: Day, hour: int) -> float | None:
    """How much deeper these two hours were than the rest of the day, if enough is known."""

    two_hours = range(hour * 60, (hour + 2) * 60)
    here = [value for minute, value in day.items() if minute in two_hours]
    elsewhere = [value for minute, value in day.items() if minute not in two_hours]
    if FIVE * len(here) < HERE or FIVE * len(elsewhere) < ELSEWHERE:
        return None
    return sum(here) / len(here) - sum(elsewhere) / len(elsewhere)


def _beaten(days: Sequence[tuple[float, ...]], best: float) -> float:
    """How often the best pair of hours does as well, with whole days turned round."""

    middle = len(days) // 2
    one, other = _all_ways(days[:middle]), _all_ways(days[middle:])
    # The same days always give the same answer.
    dice = Random(len(days))
    throws = ((dice.choice(one), dice.choice(other)) for _ in range(THROWS))
    beaten = [throw for throw in throws if max(map(add, *throw)) >= best]
    return (len(beaten) + 1) / (THROWS + 1)


def _all_ways(days: Sequence[tuple[float, ...]]) -> list[tuple[float, ...]]:
    """The sums over these days for each pair of hours, every way they can be turned."""

    ways = [(0.0,) * len(days[0])]
    for day in days:
        ways = [tuple(map(turn, way, day)) for way in ways for turn in (add, sub)]
    return ways
