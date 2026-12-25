"""The page "Focus and strain": what Cortex concludes, from what, and what somebody can do about it.

It says how long somebody has been with one thing and which facts speak of hard going. It has
no word for a mind: nobody is called focused, divided or stressed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import (
    FocusView,
    HowRow,
    Lane,
    LearnedView,
    Quieted,
    Stroke,
    Timetable,
    Word,
)
from cortex.services.presentation.hours import at_hour, ticks
from cortex.services.presentation.quieted import NOTHING
from cortex.services.presentation.words import (
    MINUTE_MS,
    Calendar,
    count,
    listed,
    number,
    sentence,
)

Unknown = Literal["paused", "on a call", "not told", "too little seen"]
"""Why nobody can tell just now. ``not told``: what is in front does not say what is in it."""

HALF_HOUR_MS = 30 * MINUTE_MS
ANSWERS = (
    Word(word="easy", label="Easy"), Word(word="usual", label="As usual"),
    Word(word="hard", label="Hard going"),
)
"""To the question how the last half hour was, from left to right."""
_SAID = {word.word: word.label for word in ANSWERS}
_HALF = 30
_DAY_SHOWS = (8, 18)
_UNKNOWN: dict[Unknown, tuple[str, str]] = {
    "paused": ("Paused", NOTHING),
    "on a call": ("You are on a call.", "Nothing is looked at meanwhile."),
    "not told": ("{} doesn’t say what is in it.", "So Cortex can’t tell how long you stay with one thing."),
    "too little seen": ("Nothing to say yet.", "It takes a few minutes of work."),
}


_CAMERA = {
    "": "",
    "too early": "Whether the camera helps with that, nobody can say yet.",
    "helps": "The camera helps with that.",
    "adds nothing": "The camera hasn’t helped with that so far.",
}


@dataclass(frozen=True, slots=True)
class TaughtFacts:
    """What their answers have taught."""

    told: int = 0
    open: bool = False
    of: int = 0
    right: int = 0
    simple: int = 0
    """These three are about the last of them."""
    camera: Literal["", "too early", "helps", "adds nothing"] = ""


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
    said: tuple[Literal["hard", "usual", "easy"], int] | None = None
    """What they said last of how it was, and when. Not for longer than it holds."""
    holds: int = 0
    """Until when that counts, if it was "hard going"."""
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
    taught: TaughtFacts = TaughtFacts()
    looks_hard: int | None = None
    """Since when it looks like one of their hard half hours, as far as their answers have taught
    that."""


def compose_focus(facts: FocusFacts, calendar: Calendar, *, rev: int) -> FocusView:
    if not facts.on:
        return FocusView(
            rev=rev, on=False, title="Switched off.",
            text="Cortex doesn’t look at how long you stay with one thing. What it knew stays until you"
            " erase it.",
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
        how=_how(facts, calendar), learned=_learned(facts.taught),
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
    if not said and facts.looks_hard is not None and facts.said is None:
        said = "This looks like one of your hard half hours."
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


def _how(facts: FocusFacts, calendar: Calendar) -> HowRow:
    """What somebody has said counts for the last half hour. After that they can say it anew, also
    while "hard going" still holds."""

    here = " on this Mac" if facts.other_macs else ""
    if facts.said is None:
        return HowRow(
            text=f"If it was hard going, Cortex helps sooner{here} for two hours, and offers a break"
            " earlier.",
            answers=ANSWERS,
        )
    word, at = facts.said
    text = f"{_SAID[word]}, you said {calendar.when(at, facts.now)}."
    if facts.holds > facts.now:
        text += f" That holds{here} until about {calendar.clock(_about(facts.holds))}."
    if facts.now - at < HALF_HOUR_MS:
        return HowRow(text=text, said=Word(word=word, label="Take it back"))
    return HowRow(text=text, answers=ANSWERS)


_BEGINS = 20
"""So many answers, and it begins to guess."""


def _learned(taught: TaughtFacts) -> LearnedView:
    """How often it would have been right about their last answers, beside the better of two guesses
    that need no Cortex: always what they say most, and always what they said last."""

    if taught.told < _BEGINS or not taught.of:
        return LearnedView(
            title=sentence(f"{count(taught.told, 'answer')} so far") if taught.told else "Nothing yet.",
            text=f"After {number(_BEGINS)} answers Cortex begins to guess, and keeps that to itself until"
            " it is right often enough.",
        )
    last, right = f"your last {number(taught.of)} answers", number(taught.right)
    score = f"Of {last} it would have guessed {right}, and a simple rule {number(taught.simple)}."
    if not taught.open:
        title, but = "It can’t tell yet.", "That may be luck, so" if taught.right > taught.simple else "So"
        said = f"{score} {but} it says nothing."
    else:
        title = "It has learned to tell."
        if taught.right <= taught.simple:
            score = (
                f"Of {last} a simple rule would have guessed as many as Cortex."
                " If that goes on, it falls silent."
            )
        said = f"{score} When a half hour looks hard, a break is offered sooner."
    return LearnedView(title=title, text=f"{said} {_CAMERA[taught.camera]}".strip())


def _about(unix_ms: int) -> int:
    """To the quarter of an hour. To the minute it would be a clock that runs down."""

    quarter = 15 * MINUTE_MS
    return (unix_ms + quarter // 2) // quarter * quarter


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


__all__ = ["ANSWERS", "HALF_HOUR_MS", "FocusFacts", "TaughtFacts", "Unknown", "compose_focus"]
