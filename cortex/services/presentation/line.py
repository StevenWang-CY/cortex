"""The line of a day: where somebody was and when, how heavy it is, and what a press on it finds."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from math import ceil

from cortex.libs.schemas.views import Lane, Mark, Part, Stroke, Timetable, Underline, Word
from cortex.services.presentation.facts import Facts, MacLane, Stay, Stretch
from cortex.services.presentation.hours import at_hour, day_of, ticks
from cortex.services.presentation.words import (
    HOUR_MS,
    MINUTE_MS,
    Calendar,
    duration,
    listed,
    sentence,
)

BREAK_MS = 5 * MINUTE_MS
WALK_MS = 10 * MINUTE_MS
"""Getting from one Mac to another within this time is not a break."""

_SHORTEST_MS = MINUTE_MS
_DAY_SHOWS = (8, 18)
_FIVE_MS = 5 * MINUTE_MS
_NEAR_MS = 12 * MINUTE_MS
"""How often the weight of the line is given, and how far around each place it looks."""
_FRESH_MS = 15 * MINUTE_MS
_SETTLES_MS = 25 * MINUTE_MS
"""The last quarter of an hour has no weight yet, and before that it comes slowly. So the
line tells how it was, and nobody can watch it."""


# -- where somebody was -----------------------------------------------------


def tidy(stays: Iterable[Stay]) -> list[Stay]:
    """One person is in one place. Join touching stays, and let a later one win.

    Two Macs may each report a few minutes the other also claims, because the
    clock at one is a little wrong, or a touch on the way out counted.
    """

    line: list[Stay] = []
    for stay in sorted(stays, key=lambda s: (s.start, s.end)):
        if stay.end <= stay.start:
            continue
        last = line[-1] if line else None
        if last is None or stay.start > last.end:
            line.append(stay)
        elif stay.mac == last.mac:
            line[-1] = replace(last, end=max(last.end, stay.end))
        elif stay.end > last.end:
            line[-1] = replace(last, end=stay.start)
            line.append(stay)
        # A stay wholly inside another one, elsewhere, was a passing touch.
    return [stay for stay in line if stay.end - stay.start >= _SHORTEST_MS]


def total(stays: Iterable[Stay]) -> int:
    return sum(stay.end - stay.start for stay in stays)


def working_since(stays: Sequence[Stay]) -> int:
    """Where the present stretch of work began, across Macs."""

    start = stays[-1].start
    for earlier, later in zip(reversed(stays[:-1]), reversed(stays), strict=False):
        if later.start - earlier.end > (WALK_MS if earlier.mac != later.mac else BREAK_MS):
            break
        start = earlier.start
    return start


# -- the drawing ------------------------------------------------------------


def scale(days: Mapping[date, Sequence[Stay]], now: int, calendar: Calendar) -> tuple[int, int]:
    """The even hours that show all of these days, on one scale."""

    first, last = _DAY_SHOWS
    for day, stays in days.items():
        midnight = at_hour(day, 0, calendar)
        for stay in stays:
            first = min(first, (stay.start - midnight) // HOUR_MS)
            last = max(last, -((midnight - stay.end) // HOUR_MS))
        if day == day_of(now, calendar):
            last = max(last, (now - midnight) // HOUR_MS + 1)
    return first - first % 2, last + last % 2


def table(
    day: date,
    stays: Sequence[Stay],
    facts: Facts,
    hours: tuple[int, int],
    calendar: Calendar,
    *,
    pressed: bool,
) -> Timetable:
    """``pressed``: it is drawn so large that somebody can press on a stretch of it."""

    first, last = hours
    now = facts.now if day == day_of(facts.now, calendar) else None
    macs = [mac for mac in facts.macs if not mac.gone or any(stay.mac == mac.id for stay in stays)]
    lanes = {mac.id: index for index, mac in enumerate(macs)}
    told = {mac.id for mac in macs if mac.here}
    here = [stay for stay in stays if stay.mac in told]
    readings = {reading.at: reading.undivided for reading in facts.readings} if told else {}
    pieces, hard = (longest(on_the_line(parts, here)) for parts in (facts.pieces, facts.hard))
    marks = sorted((at, mac) for mac, at in facts.marks if mac in lanes and day_of(at, calendar) == day)
    return Timetable(
        start=at_hour(day, first, calendar),
        end=at_hour(day, last, calendar),
        now=now,
        ticks=ticks(day, first, last, calendar),
        lanes=tuple(_lane(mac, calendar) for mac in macs),
        strokes=tuple(
            Stroke(
                lane=lanes[stay.mac], start=stay.start, end=stay.end,
                weight=_weight(stay, readings, now) if stay.mac in told else (),
            )
            for stay in stays
            if stay.mac in lanes
        ),
        underlined=tuple(
            Underline(lane=lanes[mac], start=part.start, end=part.end, text=part.what)
            for mac in told
            for part in hard
        ),
        marks=tuple(Mark(lane=lanes[mac], at=at) for at, mac in marks),
        parts=_parts(here, facts, calendar) if pressed and not facts.hide_words else (),
        spoken=_spoken(stays, macs, calendar, pieces, hard),
    )


def on_the_line(parts: Iterable[Stretch], stays: Sequence[Stay]) -> list[Stretch]:
    """No stretch is longer than the line it is about. Where the line was forgotten, so is the rest."""

    found = []
    for part in parts:
        over = [stay for stay in stays if stay.start < part.end and part.start < stay.end]
        if over:
            begin, end = max(part.start, over[0].start), min(part.end, over[-1].end)
            found.append(replace(part, start=begin, end=end))
    return found


_EASY = Word(word="easy", label="It was easy")
_HARD = Word(word="hard", label="It was hard going")
_NOT_ONE = Word(word="not one thing", label="It wasn’t")


def _parts(here: Sequence[Stay], facts: Facts, calendar: Calendar) -> tuple[Part, ...]:
    """What a press on the line finds: what was hard going, else a piece, else the hours."""

    def part(over: Stretch | Stay, what: str, *words: Word) -> Part:
        said = f"{calendar.span(over.start, over.end)}{what and f', {what}'}"
        return Part(start=over.start, end=over.end, said=sentence(said), told=bool(what), words=words)

    return (
        *(part(hard, hard.what, _EASY) for hard in on_the_line(facts.hard, here)),
        *(part(one, "in one piece", _NOT_ONE, _HARD) for one in on_the_line(facts.pieces, here)),
        *(part(stay, "", _HARD) for stay in here),
    )


def longest(parts: Sequence[Stretch], count: int = 2) -> list[Stretch]:
    """Those that say most, in order of time."""

    most = sorted(parts, key=lambda part: part.start - part.end)[:count]
    return sorted(most, key=lambda part: part.start)


def _weight(stay: Stay, readings: Mapping[int, float], now: int | None) -> tuple[int, ...]:
    """How heavy the line is along a stay, from 0 to 100."""

    long = stay.end - stay.start
    pieces = max(1, ceil(long / _FIVE_MS))
    found = []
    for piece in range(pieces + 1):
        moment = stay.start + long * piece // pieces
        heavy = whole = 0.0
        for at in _fives(max(stay.start, moment - _NEAR_MS), min(stay.end, moment + _NEAR_MS)):
            # The nearer count for more. Five minutes that nobody could tell anything
            # about make the line no heavier.
            near = _NEAR_MS - abs(at - _FIVE_MS // 2 - moment)
            whole += near
            heavy += near * max(0.0, 2 * readings.get(at, 0.0) - 1)
        settled = 1.0 if now is None else _ease((now - _FRESH_MS - moment) / _SETTLES_MS)
        found.append(round(100 * settled * heavy / (whole or 1)))
    return tuple(found) if any(found) else ()


def _fives(begin: int, end: int) -> range:
    """The ends of all the five minutes by the clock that lie between two moments."""

    return range(-(-begin // _FIVE_MS) * _FIVE_MS + _FIVE_MS, end + 1, _FIVE_MS)


def _ease(part: float) -> float:
    part = min(1.0, max(0.0, part))
    return part * part * (3 - 2 * part)


def _lane(mac: MacLane, calendar: Calendar) -> Lane:
    away = mac.away_since
    note = None if away is None else f"away since {calendar.clock(away)}"
    return Lane(label=mac.label, note=note, here=mac.here)


def _spoken(
    stays: Sequence[Stay],
    macs: Sequence[MacLane],
    calendar: Calendar,
    pieces: Sequence[Stretch],
    hard: Sequence[Stretch],
) -> str:
    """What the drawing shows, for those who listen."""

    if not stays:
        return "No work recorded."
    labels = {mac.id: mac.label for mac in macs}
    where = [labels.get(stay.mac, "another Mac") if len(macs) > 1 else "" for stay in stays]
    said = [work(duration(total(stays)), zip(stays, where, strict=True), calendar)]
    if pieces:
        parts = [calendar.span(part.start, part.end) for part in pieces]
        said.append(sentence(f"in one piece from {listed(parts)}"))
    said += [sentence(f"{part.what}, from {calendar.span(part.start, part.end)}") for part in hard]
    return " ".join(said)


def work(whole: str, stays: Iterable[tuple[Stay | Stroke, str]], calendar: Calendar) -> str:
    """"One hour forty-three of work: 8:32 to 10:15 on Mac Studio.", each stay with the name of its Mac, if that says anything."""

    parts = [
        calendar.span(stay.start, stay.end) + (f" on {mac}" if mac else "") for stay, mac in stays
    ]
    return sentence(f"{whole} of work: {listed(parts)}")
