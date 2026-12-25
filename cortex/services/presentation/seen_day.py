"""What the camera has read all through today, as a line around what is usual for this person.

It says how high and how low, and never what that means: the heart of somebody at a desk goes up and
down by more than most of what one would like to read into it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Final

from cortex.libs.schemas.views import Curve, SeenDay
from cortex.services.presentation.hours import at_hour, day_of, ticks
from cortex.services.presentation.words import HOUR_MS, Calendar

FIVE_MS: Final = 5 * 60_000
_DAY_SHOWS: Final = (8, 18)
_LEAST: Final = 3
"""So many five minutes, and there is a line."""
_MORE: Final = 0.05
"""Eyes that are closed for so much more of the time than usual are worth a word, if they have been for a
quarter of an hour. Of people who were awake and sat down anew eight in a hundred were so far above their
usual (MCD-rPPG). That is all it says, and not that anybody is tired."""
_JUST_NOW: Final = 15 * 60_000


@dataclass(frozen=True, slots=True)
class _Kind:
    name: str
    unit: str
    below: float
    above: float
    """How far the line goes from the usual, down and up. It is the same every day, so that a flat line
    is a day like others and none is made to look like more than it is."""
    sign: str = ""
    times: int = 1


_KINDS: Final = {
    "pulse": _Kind("Pulse", "a minute", 15, 15),
    "breathing": _Kind("Breathing", "a minute", 5, 5),
    "closed": _Kind("Eyes closed", "of the time", 3, 9, sign="%", times=100),
}


@dataclass(frozen=True, slots=True)
class SeenFacts:
    now: int
    began: int
    """When the day began that they are at."""
    read: Mapping[str, Sequence[tuple[int, float]]] = field(default_factory=dict)
    """By kind: when five minutes began, and what they had."""
    usual: Mapping[str, float] = field(default_factory=dict)


def compose_seen(facts: SeenFacts, calendar: Calendar) -> SeenDay | None:
    """``None`` as long as there is next to nothing to draw."""

    read = {name: _calm(facts.read[name]) for name in _KINDS if len(facts.read.get(name, ())) >= _LEAST}
    if not read:
        return None
    day = day_of(facts.began, calendar)
    midnight = at_hour(day, 0, calendar)
    begins = min(points[0][0] for points in read.values())
    over = max(points[-1][0] for points in read.values()) + FIVE_MS
    first = min(_DAY_SHOWS[0], (begins - midnight) // HOUR_MS)
    last = max(_DAY_SHOWS[1], -((midnight - over) // HOUR_MS))
    first, last = first - first % 2, last + last % 2
    return SeenDay(
        start=at_hour(day, first, calendar), end=at_hour(day, last, calendar),
        ticks=ticks(day, first, last, calendar), first=begins,
        curves=tuple(
            _curve(_KINDS[name], points, begins, facts.usual.get(name)) for name, points in read.items()
        ),
        note=" ".join(filter(None, (
            "The thin line is your usual. A pulse goes up and down by itself, so a quarter of an hour says"
            " little." if any(name in facts.usual for name in read)
            else "The thin line is the middle of today. After five days it is your usual.",
            _closed_more(facts, calendar),
        ))),
    )  # fmt: skip


def _closed_more(facts: SeenFacts, calendar: Calendar) -> str:
    """A fact about lids, and no more than that: whoever reads it knows better what it means."""

    usual, points = facts.usual.get("closed"), facts.read.get("closed", ())
    if usual is None or not points or facts.now - points[-1][0] - FIVE_MS > _JUST_NOW:
        return ""
    since, many = facts.now, 0
    for at, value in reversed(points):
        if value < usual + _MORE or since - at > 3 * FIVE_MS and many:
            break
        since, many = at, many + 1
    return f"Your eyes have been closed more than usual since {calendar.clock(since)}." if many >= _LEAST else ""


def _calm(points: Sequence[tuple[int, float]]) -> list[tuple[int, float]]:
    """Each with those beside it: the middle of a quarter of an hour. One five minutes that stands out by
    itself was mostly misread."""

    by_five = dict(points)
    return [
        (at, median([by_five[beside] for beside in (at - FIVE_MS, at, at + FIVE_MS) if beside in by_five]))
        for at in sorted(by_five)
    ]


def _curve(kind: _Kind, points: Sequence[tuple[int, float]], begins: int, usual: float | None) -> Curve:
    values = [kind.times * value for _, value in points]
    middle = kind.times * usual if usual is not None else median(values)

    def height(value: float) -> int:
        return min(100, max(0, round(100 * (value - middle + kind.below) / (kind.below + kind.above))))

    heights: list[int | None] = [None] * ((points[-1][0] - begins) // FIVE_MS + 1)
    for (at, _), value in zip(points, values, strict=True):
        heights[(at - begins) // FIVE_MS] = height(value)
    low, high = round(min(values)), round(max(values))
    said = f"{low} to {high}{kind.sign} {kind.unit}" if low != high else f"{low}{kind.sign} {kind.unit}"
    if usual is not None:
        said += f", usually {round(middle)}{kind.sign}"
    return Curve(name=kind.name, said=said, usual=height(middle), heights=tuple(heights))


__all__ = ["FIVE_MS", "SeenFacts", "compose_seen"]
