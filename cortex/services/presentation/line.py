"""The line of a day: where somebody was and when, how heavy it is, and what a press on it finds."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from math import ceil

from cortex.libs.schemas.views import Lane, Mark, Part, Stroke, Tick, Timetable, Underline, Word
from cortex.link.strokes import BREAK_MS
from cortex.services.presentation.facts import Facts, MacLane, Stay, Stretch
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of, next_morning, ticks
from cortex.services.presentation.words import (
    HOUR_MS,
    MINUTE_MS,
    Calendar,
    count,
    duration,
    listed,
    number,
    sentence,
)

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
line tells how it was, and nobody can watch it. A day that is over has all of it."""
_CLOSE_MS = 10 * MINUTE_MS
_READ_ALOUD = 4
"""For those who listen."""
NOTHING_RECORDED = "No work recorded."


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


def is_a_break(last: Stay, mac: str, back: int) -> bool:
    """Between a stay and the moment in which they are back at this or another Mac. Nobody else
    decides what a break is."""

    return back - last.end >= (BREAK_MS if mac == last.mac else WALK_MS)


def without_breaks(stays: Iterable[Stay]) -> list[list[Stay]]:
    """The stays between which there was no break, together."""

    found: list[list[Stay]] = []
    for stay in tidy(stays):
        if not found or is_a_break(found[-1][-1], stay.mac, stay.start):
            found.append([])
        found[-1].append(stay)
    return found


def without(stays: Iterable[Stay], parts: Iterable[Stretch]) -> list[Stay]:
    """What is left of the stays once these parts are cut out."""

    left = list(stays)
    for part in parts:
        left = [
            piece for stay in left
            for piece in (
                replace(stay, end=min(stay.end, part.start)), replace(stay, start=max(stay.start, part.end)),
            )
            if piece.end > piece.start
        ]  # fmt: skip
    return left


# -- which day it is for them -------------------------------------------------


@dataclass(frozen=True, slots=True)
class TheirDay:
    """The day that somebody is at. Moments are Unix milliseconds."""

    date: date
    began: int
    until: int
    """From then on it is over, unless they were there a little before."""


def their_day(stays: Iterable[Stay], now: int, calendar: Calendar) -> TheirDay:
    """A day begins at four in the morning. But nobody's evening ends in the middle of their work:
    whoever is still up then is at the day before, until they have had a break. And what they did
    in that night is no part of the day that begins after it."""

    day, stretches = day_of(now, calendar), without_breaks(stays)
    began, until = at_hour(day, NIGHT_ENDS, calendar), next_morning(now, calendar)
    ends = stretches[-1][-1].end + BREAK_MS if stretches else 0
    night = [stretch for stretch in stretches if stretch[0].start < began]
    if not night or (over := night[-1][-1].end + BREAK_MS) <= began:
        return TheirDay(day, began, max(until, ends))
    if now < over:
        return replace(their_day(stays, night[-1][0].start, calendar), until=over)
    # They may have pressed something before anybody saw that they were back.
    back = [stretch[0].start - BREAK_MS for stretch in stretches[len(night) :]]
    return TheirDay(day, max([over, *back[:1]]), max(until, ends))


def edges(day: date, stays: Iterable[Stay], calendar: Calendar) -> tuple[int, int]:
    """Between which moments all of a day lies, as it is drawn, whoever is at it and whoever was. The
    night before it, if somebody worked through that, is no part of it. Its own is, to the end."""

    morning, next_one = (
        at_hour(each, NIGHT_ENDS, calendar) for each in (day, day + timedelta(days=1))
    )
    first, until = morning, next_one
    for stretch in without_breaks(stays):
        over = stretch[-1].end + BREAK_MS
        if stretch[0].start < morning:
            first = max(first, over)
        elif stretch[0].start < next_one:
            until = max(until, over)
    return first, until


# -- the drawing ------------------------------------------------------------


def scale(
    days: Mapping[date, Sequence[Stay]], today: date, moments: Iterable[int | None], calendar: Calendar
) -> tuple[int, int]:
    """The even hours that show all of these days on one scale, and those of these moments that are
    on the one that somebody is at."""

    first, last = _DAY_SHOWS
    for day, stays in days.items():
        midnight, spans = at_hour(day, 0, calendar), [(stay.start, stay.end) for stay in stays]
        if day == today:
            began = at_hour(day, NIGHT_ENDS, calendar)
            spans += [(moment, moment) for moment in moments if moment is not None and moment >= began]
        for start, end in spans:
            first = min(first, (start - midnight) // HOUR_MS)
            last = max(last, -((midnight - end) // HOUR_MS))
    return first - first % 2, last + last % 2


def table(
    day: date,
    stays: Sequence[Stay],
    facts: Facts,
    hours: tuple[int, int],
    calendar: Calendar,
    *,
    now: int | None,
    agreed: int | None,
    pressed: bool,
) -> Timetable:
    """``facts`` have what was said on this day and on no other. ``now`` is the moment at which the day
    stands, if somebody is at it. If a pause goes on from the day before, that is the first hour.
    ``agreed`` is when the pause is over. ``pressed``: it is drawn so large that somebody can press
    on a stretch of it."""

    first, last = hours
    start = at_hour(day, first, calendar)
    macs = [mac for mac in facts.macs if not mac.gone or any(stay.mac == mac.id for stay in stays)]
    lanes = {mac.id: index for index, mac in enumerate(macs)}
    told = {mac.id for mac in macs if mac.here}
    here = [stay for stay in stays if stay.mac in told]
    readings = {reading.at: reading.undivided for reading in facts.readings} if told else {}
    pieces, hard = (longest(on_the_line(parts, here)) for parts in (facts.pieces, facts.hard))
    marks = sorted((at, mac) for mac, at in facts.marks if mac in lanes)
    goes_on = None if facts.is_over else now
    return Timetable(
        start=start,
        end=at_hour(day, last, calendar),
        now=None if now is None else max(start, now),
        agreed=None if agreed is None else Tick(at=agreed, label=calendar.clock(agreed)),
        ticks=ticks(day, first, last, calendar),
        lanes=tuple(Lane(label=mac.label, here=mac.here) for mac in macs),
        strokes=tuple(
            Stroke(
                lane=lanes[stay.mac], start=stay.start, end=stay.end,
                weight=_weight(stay, readings, goes_on) if stay.mac in told else (),
            )
            for stay in stays
            if stay.mac in lanes
        ),
        underlined=tuple(
            Underline(lane=lanes[mac], start=part.start, end=part.end, text=part.what)
            for mac in told
            for part in hard
        ),
        marks=tuple(
            Mark(lane=lanes[mac], at=at, said=f"Cortex spoke at {calendar.clock(at)}.") for at, mac in marks
        ),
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
    """What a press on the line finds: what was hard going, else time with one thing, else the hours.
    It is said in full, because there is an answer to it."""

    def part(over: Stretch | Stay, said: str, *words: Word) -> Part:
        when = calendar.span(over.start, over.end)
        return Part(
            start=over.start, end=over.end, said=sentence(said or when), told=bool(said),
            words=words if facts.estimated else (),
        )

    return (
        *(part(hard, _was_hard(hard, calendar), _EASY) for hard in on_the_line(facts.hard, here)),
        *(
            part(one, f"{calendar.span(one.start, one.end)}, with one thing", _NOT_ONE, _HARD)
            for one in on_the_line(facts.pieces, here)
        ),
        *(part(stay, "", _HARD) for stay in here),
    )


_HARD_GOING = "hard going"
"""What an underline says, in every sentence about one. Then comes the fact, if they have not said so
themselves."""


def _was_hard(part: Stretch, calendar: Calendar) -> str:
    """"14:46 to 15:07 was hard going: the same error"."""

    what = part.what if part.what.startswith(_HARD_GOING) else f"{_HARD_GOING}: {part.what}"
    return f"{calendar.span(part.start, part.end)} was {what}"


def hard_going(part: Stretch, calendar: Calendar) -> str:
    """"Hard going from 14:46 to 15:07: the same error"."""

    when = calendar.span(part.start, part.end)
    if part.what.startswith(_HARD_GOING):
        return f"{part.what}, from {when}"
    return f"{_HARD_GOING} from {when}: {part.what}"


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


def _spoken(
    stays: Sequence[Stay],
    macs: Sequence[MacLane],
    calendar: Calendar,
    pieces: Sequence[Stretch],
    hard: Sequence[Stretch],
) -> str:
    """What the drawing shows, for those who listen."""

    if not stays:
        return NOTHING_RECORDED
    labels = {mac.id: mac.label for mac in macs}
    where = [labels.get(stay.mac, "another Mac") if len(macs) > 1 else "" for stay in stays]
    said = [when_there(duration(total(stays)), zip(stays, where, strict=True), calendar)]
    if pieces:
        parts = [calendar.span(part.start, part.end) for part in pieces]
        said.append(sentence(f"with one thing from {listed(parts)}"))
    said += [sentence(hard_going(part, calendar)) for part in hard]
    return " ".join(said)


def when_there(
    whole: str, stays: Iterable[tuple[Stay | Stroke, str]], calendar: Calendar
) -> str:
    """"One hour forty-three at the Mac: 8:32 to 10:15.", each stay with the name of its Mac, if that
    says anything. Whoever listens cannot skip a line, so what lies close together is read as one,
    and only the longest are read."""

    read: list[tuple[int, int, str]] = []
    for stay, mac in stays:
        if read and read[-1][2] == mac and stay.start - read[-1][1] < _CLOSE_MS:
            read[-1] = read[-1][0], stay.end, mac
        else:
            read.append((stay.start, stay.end, mac))
    long = sorted(sorted(read, key=lambda part: part[0] - part[1])[:_READ_ALOUD])
    names = {mac for *_, mac in read if mac}
    where = f"{number(len(names))} Macs" if len(names) > 1 else "".join(names) or "the Mac"
    parts = [
        calendar.span(start, end) + (f" on {mac}" if len(names) > 1 else "") for start, end, mac in long
    ]
    if rest := len(read) - len(long):
        parts.append(count(rest, "shorter one"))
    return sentence(f"{whole} at {where}: {listed(parts)}")
