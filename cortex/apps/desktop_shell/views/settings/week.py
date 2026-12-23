"""The quiet hours of a week: which they are, and that in words. No Qt."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from itertools import groupby
from typing import Final

from cortex.services.presentation.words import Calendar, count, listed

DAYS: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
HOURS: Final = 24

Span = tuple[int, int]
"""From one hour to another."""
Week = Mapping[str, tuple[Span, ...]]
"""``{"monday": ((9, 11), (18, 24))}``: the quiet hours of each day, in order and apart from each
other. A night is two of them. A day that is not mentioned has none."""
Place = tuple[int, int]
"""A day, counted from nothing, and an hour of it."""
_WHOLE: Final = ((0, HOURS),)
"""A day that is quiet from its beginning to its end."""


def week_of(found: object) -> Week:
    """A week that came from outside. What makes no sense in it is left out."""

    if not isinstance(found, Mapping):
        return {}
    return _week({name: _hours(found.get(name)) for name in DAYS})


def _hours(spans: object) -> set[int]:
    """Every hour in them, one by one."""

    hours: set[int] = set()
    for span in spans if isinstance(spans, Sequence) else ():
        match span:
            case [int(begin), int(end)]:
                hours |= {*range(max(0, begin), min(HOURS, end))}
    return hours


def _week(hours: Mapping[str, Iterable[int]]) -> Week:
    return {name: spans for name, day in hours.items() if (spans := _spans(day))}


def _spans(hours: Iterable[int]) -> tuple[Span, ...]:
    """Hours in a row are one."""

    found: list[Span] = []
    for hour in sorted(hours):
        if found and found[-1][1] == hour:
            found[-1] = found[-1][0], hour + 1
        else:
            found.append((hour, hour + 1))
    return tuple(found)


# -- drawing on it ----------------------------------------------------------


def span_at(week: Week, place: Place) -> Span | None:
    """The quiet hours that this one belongs to."""

    day, hour = place
    return next((span for span in week.get(DAYS[day], ()) if span[0] <= hour < span[1]), None)


def is_quiet(week: Week, place: Place) -> bool:
    return span_at(week, place) is not None


def drawn(week: Week, places: Iterable[Place], quiet: bool) -> Week:
    """The week after somebody has drawn over these places, or wiped them."""

    hours = {name: _hours(week.get(name)) for name in DAYS}
    for day, hour in places:
        (hours[DAYS[day]].add if quiet else hours[DAYS[day]].discard)(hour)
    return _week(hours)


# -- in words ---------------------------------------------------------------


def hour_in_words(hour: int, calendar: Calendar) -> str:
    """"9", or "9 am". Those that have a name of their own are called by it."""

    if hour % HOURS == 0:
        return "midnight"
    if hour % HOURS == 12 and not calendar.hours24:
        return "noon"
    return calendar.of_day(hour % HOURS)


def in_words(week: Week, calendar: Calendar) -> str:
    """"Quiet on weekdays from 9 to 11." There are two ways to say it, and the shorter one is it."""

    return _said(_shorter(week, calendar), calendar)


def in_short(week: Week, calendar: Calendar) -> str:
    """The same as long as somebody would like to read it, and then only how much it is: which
    hours they are stands in the drawing."""

    by_day = _shorter(week, calendar)
    alike = {spans for spans in by_day if spans}
    if len(alike) <= 2 and all(len(spans) <= 2 for spans in alike):
        return _said(by_day, calendar)
    hours, days = sum(end - begin for spans in week.values() for begin, end in spans), len(week)
    return f"Quiet for {hours} hours, on {'every day' if days == len(DAYS) else count(days, 'day')}."


def _shorter(week: Week, calendar: Calendar) -> Sequence[tuple[Span, ...]]:
    by_day = [week.get(name, ()) for name in DAYS]
    return min((by_day, _with_whole_nights(by_day)), key=lambda days: len(_said(days, calendar)))


def _with_whole_nights(by_day: Sequence[tuple[Span, ...]]) -> list[tuple[Span, ...]]:
    """The same, with each night as one span of the day on which it begins: from 22 to 31 is
    from 22 to 7. What lasts a day or longer cannot be said like that, and stays in two."""

    found = [list(spans) for spans in by_day]
    for day, spans in enumerate(by_day):
        after = by_day[(day + 1) % len(by_day)]
        if not spans or not after:
            continue
        (late, end), (begin, early) = spans[-1], after[0]
        if end == HOURS and begin == 0 and early < late:
            found[day][-1] = late, HOURS + early
            found[(day + 1) % len(by_day)].remove((begin, early))
    return [tuple(spans) for spans in found]


def _said(by_day: Sequence[tuple[Span, ...]], calendar: Calendar) -> str:
    alike: dict[tuple[Span, ...], list[int]] = {}
    for day, spans in enumerate(by_day):
        if spans:
            alike.setdefault(spans, []).append(day)
    if set(by_day) == {_WHOLE}:
        return "Quiet all week."
    said = [f"{_days(days)} {_when(spans, calendar)}" for spans, days in alike.items()]
    if not said:
        return ""
    return f"Quiet {', '.join(said[:-1])}, and {said[-1]}." if said[1:] else f"Quiet {said[0]}."


def _when(spans: Sequence[Span], calendar: Calendar) -> str:
    if spans == _WHOLE:
        return "all day"
    return listed([
        f"from {hour_in_words(begin, calendar)} to {hour_in_words(end, calendar)}" for begin, end in spans
    ])


def _days(days: Sequence[int]) -> str:
    if len(days) == len(DAYS):
        return "every day"
    if tuple(days) == tuple(range(5)):
        return "on weekdays"
    names = [DAYS[day].capitalize() for day in days]
    # Days in a row have the same distance to their place in the list.
    runs = len(list(groupby(enumerate(days), key=lambda pair: pair[1] - pair[0])))
    return f"{names[0]} to {names[-1]}" if runs == 1 and len(days) > 2 else f"on {listed(names)}"


__all__ = [
    "DAYS", "HOURS", "Place", "Span", "Week", "drawn", "hour_in_words", "in_short", "in_words",
    "is_quiet", "span_at", "week_of",
]
