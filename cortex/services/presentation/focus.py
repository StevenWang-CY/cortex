"""The page "Focus and strain": what Cortex concludes, from what, and what somebody can do about it.

It says how long somebody has been with one thing and which facts speak of hard going. It has
no word for a mind: nobody is called focused, divided or stressed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import (
    CameraChoice,
    FocusView,
    HardRow,
    Lane,
    LookRow,
    Quieted,
    Stroke,
    Timetable,
)
from cortex.services.presentation.hours import at_hour, ticks
from cortex.services.presentation.quieted import NOTHING
from cortex.services.presentation.words import (
    MINUTE_MS,
    Calendar,
    count,
    listed,
    sentence,
)

Unknown = Literal["paused", "on a call", "not told", "too little seen"]
"""Why nobody can tell just now. ``not told``: what is in front does not say what is in it."""

_HALF = 30
_DAY_SHOWS = (8, 18)
_UNKNOWN: dict[Unknown, tuple[str, str]] = {
    "paused": ("Paused", NOTHING),
    "on a call": ("You are on a call.", "Nothing is looked at meanwhile."),
    "not told": ("{} doesn’t say what is in it.", "So Cortex can’t tell how long you stay with one thing."),
    "too little seen": ("Nothing to say yet.", "It takes a few minutes of work."),
}


@dataclass(frozen=True, slots=True)
class Look:
    """What there is to say about the camera, whether or not it is switched on."""

    on: bool = False
    asked: bool = True
    """macOS has asked the person already."""
    allowed: bool = True
    times: int = 0
    last: int | None = None
    """How often it looked today, and when last."""
    cameras: Sequence[tuple[str, str]] | None = None
    """Name for macOS, name for a person. That of this Mac comes first. ``None`` until macOS has
    said which there are."""
    used: str = ""
    """The one that it looks with. None, if this Mac has none of its own and nobody has chosen."""


@dataclass(frozen=True, slots=True)
class FocusFacts:
    now: int
    on: bool = True
    unknown: Unknown | None = None
    quieted: Quieted | None = None
    """The pause or the end of the day that is in force, if they are "paused"."""
    front: str = ""
    """The program that does not say what is in it."""
    since: int | None = None
    """They have been with one thing from then on."""
    denied: bool = False
    """It looks like that, and they have said themselves that it is not so."""
    hard: str = ""
    """The fact that says so: "the same error for twenty-seven minutes"."""
    said: int | None = None
    """When they said themselves that it is hard going."""
    holds: int = 0
    """Until when that counts."""
    last: int | None = None
    """When their last long time with one thing today ended, for whom too little was seen since."""
    mostly: str = ""
    """The program in which most of the time since then was, or most of today, if it says nothing
    about that."""
    other_macs: bool = False
    """They have some, and what they say here counts for this one alone."""
    usual: Sequence[tuple[int, float]] = ()
    """Half hours that are usual, by the minute of the day they begin in, and how undivided."""
    silent: Sequence[str] = ()
    """Browsers and editors that were in front today and are not connected."""
    look: Look = Look()


def compose_focus(facts: FocusFacts, calendar: Calendar, *, rev: int) -> FocusView:
    if not facts.on:
        return FocusView(
            rev=rev, on=False, title="Switched off.",
            text="Cortex doesn’t look at how long you stay with one thing. What it knew stays until you"
            " forget it.",
        )
    title, text = _now(facts, calendar)
    # The title says already that this one is silent. What helps is there all the same.
    missed = [facts.front] if facts.unknown == "not told" and facts.front in facts.silent else []
    silent = [] if missed else facts.silent
    return FocusView(
        rev=rev, title=title, text=text,
        usual=_usual_day(facts, calendar),
        usual_note="Your usual day, heavier where you stay with one thing." if facts.usual
        else "Your usual day will draw itself here, after five days of work.",
        silent=_silent(silent), connect=_connect(silent or missed),
        hard=_hard(facts, calendar), look=_look(facts.look, facts.now, calendar),
    )


def _now(facts: FocusFacts, calendar: Calendar) -> tuple[str, str]:
    if facts.unknown == "too little seen" and (facts.last is not None or facts.mostly):
        return _before(facts, calendar)
    if facts.unknown == "paused" and facts.quieted is not None:
        where = facts.quieted.detail.removesuffix(NOTHING).strip()
        return sentence(facts.quieted.title), f"{where} {NOTHING}".strip()
    if facts.unknown is not None:
        title, text = _UNKNOWN[facts.unknown]
        if facts.unknown == "not told" and facts.front in facts.silent:
            # The window can do something about that.
            title = "{} isn’t connected."
        return sentence(title.format(facts.front or "What is in front")), text
    said = sentence(facts.hard)
    if facts.denied:
        return "Not with one thing, as you said.", said
    if facts.since is None:
        return "With several things in the last minutes.", said
    return f"With one thing since {calendar.clock(facts.since)}.", said


def _before(facts: FocusFacts, calendar: Calendar) -> tuple[str, str]:
    """Too little is known of the last minutes, but something of what was before them."""

    silent = f"in {facts.mostly}, which doesn’t say what is in it."
    if facts.last is None:
        return "Nothing to say yet.", f"Most of today was {silent}"
    title = f"With one thing until {calendar.clock(facts.last)}."
    if facts.mostly:
        return title, f"Since then you were mostly {silent}"
    return title, "In the last minutes too little was seen."


def _silent(programs: Sequence[str]) -> str:
    if not programs:
        return ""
    are = "is" if len(programs) == 1 else "are"
    return f"{listed(programs)} {are}n’t connected, so Cortex can’t tell what you were with there."


def _connect(programs: Sequence[str]) -> str:
    if len(programs) > 1:
        return "Connect them"
    return f"Connect {programs[0]}" if programs else ""


def _hard(facts: FocusFacts, calendar: Calendar) -> HardRow:
    here = " on this Mac" if facts.other_macs else ""
    if facts.said is None:
        return HardRow(
            text=f"For the next two hours Cortex helps sooner{here}, and offers a break earlier.",
            label="Say so",
        )
    said, holds = calendar.when(facts.said, facts.now), calendar.clock(_about(facts.holds))
    return HardRow(
        text=f"Said {said}, holds{here} until about {holds}.", said=True, label="Take it back"
    )


def _about(unix_ms: int) -> int:
    """To the quarter of an hour. To the minute it would be a clock that runs down."""

    quarter = 15 * MINUTE_MS
    return (unix_ms + quarter // 2) // quarter * quarter


def _look(look: Look, now: int, calendar: Calendar) -> LookRow:
    if look.cameras is not None and not look.cameras:
        return LookRow(there=False, note="This Mac has no camera.")
    note, allow = "", ""
    if not look.asked:
        note = "macOS will ask you first."
    elif not look.allowed:
        note, allow = "macOS doesn’t let Cortex use the camera.", "Open System Settings"
    elif look.on and look.times and look.last is not None:
        times = {1: "once", 2: "twice"}.get(look.times, count(look.times, "time"))
        note = f"It has looked {times} today, last {calendar.when(look.last, now)}."
    # One that is not this Mac's own is looked with only if somebody has chosen it.
    cameras = look.cameras or ()
    if len(cameras) == 1 and look.used:
        cameras = ()
    return LookRow(
        note=note, allow=allow,
        cameras=tuple(CameraChoice(id=id, name=name, chosen=id == look.used) for id, name in cameras),
    )


def _usual_day(facts: FocusFacts, calendar: Calendar) -> Timetable:
    """One line without a date. Its hours are those of today, so that they can be drawn."""

    today = calendar.moment(facts.now).date()
    midnight, runs = at_hour(today, 0, calendar), _runs(facts.usual)
    first = min([_DAY_SHOWS[0], *(run[0][0] // 60 for run in runs)])
    last = max([_DAY_SHOWS[1], *(-(-(run[-1][0] + _HALF) // 60) for run in runs)])
    first, last = first - first % 2, last + last % 2
    return Timetable(
        start=at_hour(today, first, calendar), end=at_hour(today, last, calendar),
        ticks=ticks(today, first, last, calendar),
        lanes=(Lane(label="", here=True),),
        strokes=tuple(
            Stroke(
                lane=0, start=midnight + run[0][0] * MINUTE_MS,
                end=midnight + (run[-1][0] + _HALF) * MINUTE_MS, weight=_weight(run),
            )
            for run in runs
        ),
        spoken=_spoken(runs, midnight, calendar),
    )


def _runs(usual: Sequence[tuple[int, float]]) -> list[list[tuple[int, float]]]:
    """Half hours that follow each other are one stroke. After midnight comes after the evening."""

    runs: list[list[tuple[int, float]]] = []
    for minute, undivided in usual:
        if runs and minute < runs[-1][-1][0]:
            minute += 24 * 60
        if runs and runs[-1][-1][0] + _HALF == minute:
            runs[-1].append((minute, undivided))
        else:
            runs.append([(minute, undivided)])
    return runs


def _weight(run: Sequence[tuple[int, float]]) -> tuple[int, ...]:
    """As in the line of a day: between two half hours it is as heavy as their middle."""

    each = [max(0.0, 2 * undivided - 1) for _, undivided in run]
    around = [each[0], *each, each[-1]]
    found = tuple(round(50 * (a + b)) for a, b in zip(around, around[1:], strict=False))
    return found if any(found) else ()


def _spoken(runs: Sequence[Sequence[tuple[int, float]]], midnight: int, calendar: Calendar) -> str:
    if not runs:
        return "No usual day yet."

    def clock(minute: int) -> str:
        return calendar.clock(midnight + minute * MINUTE_MS)

    hours = listed([f"{clock(run[0][0])} to {clock(run[-1][0] + _HALF)}" for run in runs])
    most = max((half for run in runs for half in run), key=lambda half: half[1])
    said = sentence(f"on a usual day you work from {hours}")
    if most[1] <= 0.5:
        return said
    return f"{said} You stay with one thing most around {clock(most[0])}."


__all__ = ["FocusFacts", "Look", "Unknown", "compose_focus"]
