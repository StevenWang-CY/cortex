"""The same rules a second time, slowly and by the second.

Every second of a history gets what was in front, whether it is known that somebody was
there, and what it counts to. Then everything is counted. Nothing is remembered from one
question to the next, so there is nothing that could be out of date.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import accumulate, groupby, pairwise
from math import log
from typing import NamedTuple

from cortex.services.estimate.numbers import MIDDLE


class Event(NamedTuple):
    at: int
    kind: str
    """``turn``, ``here`` or ``gone``."""
    thing: str = ""
    """That is in front. Empty if nobody can tell."""
    role: str = "aside"
    reading: bool = False


class Run(NamedTuple):
    """Something in front, from the first second of it that is known to the last."""

    start: int
    end: int
    thing: str
    role: str


class Piece(NamedTuple):
    start: int
    end: int
    known: int
    thing: str


@dataclass
class AsOf:
    """How things stood at one second."""

    there: bool
    undivided: float | None = None
    aside: bool = False
    over: list[Piece] = field(default_factory=list)
    """Every piece of this and all earlier sittings that has ended."""
    piece: Piece | None = None
    deep: bool = False


def as_of(events: list[Event], now: int, later: int | None = None) -> AsOf:
    """How it stood ``now``, if ``later`` it had shown whether somebody was there."""

    known, there = _known(events, now if later is None else later)
    events = [event for event in events if event.at <= now]
    touches = [event.at for event in events if event.kind == "here"]
    begins = [at for before, at in zip([-300, *touches], touches, strict=False) if at - before >= 300]
    if not begins:
        return AsOf(there)
    fronts = _fronts(events, now)
    over: list[Piece] = []
    for begin, end in zip(begins, [*begins[1:], now], strict=True):
        counts, asides = _names([s for s in range(begin, end) if known[s]], fronts)
        pieces = _pieces(sorted(counts.items()))
        over += pieces
    if now - touches[-1] >= 300:
        return AsOf(there, over=over)
    known_of = [s for s in range(max(begins[-1], now - 300), now) if s in counts]
    seen = [s for s in known_of if counts[s]]
    result = AsOf(there, _undivided([counts[s] for s in seen]), over=over)
    result.aside = 2 * len(asides.intersection(seen)) > len(known_of)
    if pieces:
        result.piece = over.pop()
        with_it = there and max(counts) < result.piece.end
        result.deep = with_it and result.piece.thing != "" and result.piece.known >= 600
    return result


def _fronts(events: list[Event], now: int) -> list[Event]:
    """What was in front in each second."""

    fronts = [Event(0, "turn")] * now
    for event in events:
        if event.kind == "turn":
            fronts[event.at :] = [event] * (now - event.at)
    return fronts


def _known(events: list[Event], now: int) -> tuple[list[bool], bool]:
    """Whether it is known of each second that somebody was there, and whether they are now.

    A second without a touch takes one of 120 from their time, or one of 300 if there is
    something to read. While some of it is left, the next touch says that they were there.
    """

    fronts, known, there = _fronts(events, now), [False] * now, False
    signs = [event for event in events if event.kind != "turn"]
    for sign, after in pairwise([*signs, Event(now, "now")]):
        still = range(sign.at, after.at)
        there = sign.kind == "here" and sum(2 if fronts[s].reading else 5 for s in still) < 600
        if there and after.kind != "gone":
            known[sign.at : after.at] = [True] * len(still)
    return known, there


def _names(seconds: list[int], fronts: list[Event]) -> tuple[dict[int, str], set[int]]:
    """What each second of a sitting counts to, and which of them went to asides."""

    counts: dict[int, str] = {}
    asides: set[int] = set()
    home, is_work, last = None, False, None
    reading: list[Run] = []
    """The helping pages since they left the work or a tool."""
    for front, same in groupby(seconds, key=lambda second: fronts[second]):
        some = list(same)
        run = Run(some[0], some[-1] + 1, front.thing, front.role)
        if run.end - run.start < 2 and last is not None and last[0] != run.thing:
            counts.update(dict.fromkeys(some, last[0]))
            asides.update(some if last[1] else ())
            continue
        name = run.thing
        if run.role == "help":
            reading.append(run)
            if sum(page.end - page.start for page in reading) > 600:
                name, home = reading[0].thing, home if is_work else None
            else:
                name = home = home or name
        elif run.role == "tool":
            name, reading = home or name, []
            home = name
        counts.update(dict.fromkeys(some, name))
        if run.role == "work" and (not is_work or home == name or _lately(counts, run) > 60):
            if not is_work:
                counts = {s: name if thing == home else thing for s, thing in counts.items()}
            home, is_work, reading = name, True, []
        asides.update(some if run.role == "aside" else ())
        last = name, run.role == "aside"
    return counts, asides


def _lately(counts: dict[int, str], run: Run) -> int:
    """The most that this thing has had of any five minutes that ended while it was in front."""

    had = [counts.get(second) == run.thing for second in range(run.start - 300, run.end)]
    until = [*accumulate(had, initial=0)]
    return max(after - before for before, after in zip(until[1:], until[301:], strict=False))


def _pieces(seconds: list[tuple[int, str]]) -> list[Piece]:
    """All of them. The last one is not over, even if they look elsewhere just now."""

    pieces: list[Piece] = []
    first = 0
    while first < len(seconds):
        thing = seconds[first][1]
        with_it = elsewhere = look = 0
        last = first
        for place in range(first, len(seconds)):
            if seconds[place][1] == thing:
                elsewhere += look
                with_it, look, last = with_it + 1, 0, place
                continue
            look += 1
            together = elsewhere + look
            if look > 60 or (together > 60 and 10 * together > with_it + together):
                first = last + 1
                break
        else:
            first = len(seconds)
        begin = seconds[last - with_it - elsewhere + 1][0]
        pieces.append(Piece(begin, seconds[last][0] + 1, with_it + elsewhere, thing))
    return pieces


def _undivided(names: list[str]) -> float | None:
    if len(names) < 180:
        return None
    shares = [names.count(name) / len(names) for name in set(names)]
    return 1 / (1 + -sum(share * log(share) for share in shares) / MIDDLE)
