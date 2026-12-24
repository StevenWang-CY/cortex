"""A day to look at, for whoever has none yet. It is the same at every stop of the first day, and
each of them adds the one sign that it is about, with what that means. No Qt."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from cortex.libs.schemas.views import Lane, Mark, Stroke, Tick, Timetable, Underline

LINE, WEIGHT, RING, STEP, LEAN = range(5)
"""What each stop adds: the line itself, how the time was, where Cortex spoke and why, what it had to
offer, and the other Mac."""

_HOUR: Final = 3_600_000
_IN_ONE_PIECE: Final = (0, 0, 0, 8, 28, 55, 80, 95, 100, 100, 100, 95, 82, 60, 34, 12, 0, 0, 0)
"""How heavy the line is where somebody stayed with one thing: it comes slowly and goes slowly."""


def _at(hour: int, minute: int = 0) -> int:
    return hour * _HOUR + minute * _HOUR // 60


_MORNING: Final = _at(8, 30), _at(10, 50)
_LATER: Final = _at(11, 15), _at(12, 20)
_AFTER_LUNCH: Final = _at(13, 20), _at(13, 40)
_AFTERNOON: Final = _at(14, 5), _at(17, 40)
_HARD: Final = _at(11, 30), _at(12, 5)
_SPOKE: Final = _at(12)
_BY_THE_RING: Final = _at(12, 13)


@dataclass(frozen=True, slots=True)
class Said:
    """A few words on the drawing. They stand for the sign that is new, and go at the next stop."""

    words: str
    at: int
    """The time where they begin."""
    below: float
    """How far their line of writing is under the line of this Mac."""
    middle: bool = False
    """That time is in the middle of them."""


@dataclass(frozen=True, slots=True)
class Shown:
    """What there is to see at one stop."""

    table: Timetable
    says: tuple[Said, ...] = ()


_UNDER: Final = 24.0
_BESIDE: Final = -16.0
_SAYS: Final[tuple[tuple[Said, ...], ...]] = (
    (
        Said("you were here", _MORNING[0], _UNDER),
        Said("you were away", (_LATER[1] + _AFTER_LUNCH[0]) // 2, _UNDER, middle=True),
    ),
    (
        Said("hard going", _HARD[0], _UNDER),
        Said("one thing, for more than two hours", _AFTERNOON[0], _UNDER),
    ),
    # No day says what was open when. This is what an editor and a browser bring to it.
    (Said("the same error", _HARD[0], _UNDER), Said("Cortex spoke", _BY_THE_RING, _BESIDE)),
    (Said("a page that explains it", _BY_THE_RING, _BESIDE),),
    # Beside the way there, half way down.
    (Said("you changed Macs", _at(11, 17), 34.0),),
)
_SPOKEN: Final = (
    "The line is where you were at your Mac, and it stops where you were away.",
    "It is heavier in the afternoon: one thing, for more than two hours. Before noon it is"
    " underlined: that was hard going.",
    "What was hard going was the same error. There is a ring at noon: Cortex spoke.",
    "It offered a page that explains the error.",
    "There are two Macs now. At eleven the line goes over to the other one, and at two it comes back.",
)
"""The same for those who listen."""


def example(stop: int, hour: Callable[[int], str] = str) -> Shown:
    """From half past eight to twenty to six. It is over, so there is no marker. ``hour`` writes an
    hour as this Mac does."""

    there = 1 if stop >= LEAN else 0
    return Shown(_day(
        lanes=(Lane(label="This Mac", here=True), Lane(label="Another Mac"))[: 1 + there],
        strokes=tuple(
            Stroke(lane=lane, start=start, end=end, weight=weight)
            for (start, end), lane, weight in (
                (_MORNING, 0, ()), (_LATER, there, ()), (_AFTER_LUNCH, there, ()),
                (_AFTERNOON, 0, _IN_ONE_PIECE if stop >= WEIGHT else ()),
            )
        ),
        underlined=(Underline(lane=there, start=_HARD[0], end=_HARD[1], text=""),) if stop >= WEIGHT else (),
        marks=(Mark(lane=there, at=_SPOKE),) if stop >= RING else (),
        spoken=f"An example of a day. {_SPOKEN[stop]}", hour=hour,
    ), _SAYS[stop])


def nothing_yet(hour: Callable[[int], str] = str) -> Shown:
    """The same hours, before anything is drawn on them."""

    return Shown(_day(lanes=(Lane(label="This Mac", here=True),), spoken="", hour=hour))


def _day(*, spoken: str, hour: Callable[[int], str], **parts: object) -> Timetable:
    return Timetable.model_validate({
        "start": _at(8), "end": _at(18), "spoken": spoken, **parts,
        "ticks": tuple(Tick(at=_at(one), label=hour(one)) for one in range(8, 19, 2)),
    })


__all__ = ["LEAN", "LINE", "RING", "STEP", "WEIGHT", "Said", "Shown", "example", "nothing_yet"]
