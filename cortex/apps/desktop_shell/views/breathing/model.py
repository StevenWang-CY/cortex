"""The rhythm, how long it lasts, and what is said about it."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

from cortex.services.presentation.words import count

IN: Final = 4.0
OUT: Final = 6.0
"""Seconds. There is one rhythm and nothing to choose: which one it is made no difference in
the studies there are."""
BREATH: Final = IN + OUT
BREATHS: Final = 30
LASTS: Final = BREATHS * BREATH
"""Five minutes. Less did nothing in most of the studies."""
SIT_BACK: Final = 2.0
"""Seconds before the first breath, to arrive and to read what to do."""
_TURN: Final = 0.3
"""Seconds in which the dot goes out at the end of a breath, and as many in which it comes in for the
next one. It goes from the right edge to the left there, and no eye should have to jump with it."""
_WITHIN: Final = 5
"""The camera reads a pulse to within so many beats a minute (ADR 0015). Less is no change."""

WORDS: Final = (("Breathe in as it rises.", "Breathe in"), ("Breathe out as it falls.", "Breathe out"))
"""For each way of the line: what is written, and what is said to those who listen."""
ABOUT: Final = "In for four seconds, out for six."


@dataclass(frozen=True, slots=True)
class Place:
    """Where one is on the line. All of it is one breath."""

    way: Literal[0, 1]
    """Up, or down."""
    x: float
    """From 0 to 1, as time goes by."""
    y: float
    """From 0 at the bottom to 1 at the top."""
    seen: float = 1.0
    """How much of the dot is there."""


def where(seconds: float) -> Place:
    """So long after the first breath. One follows the other without a jump."""

    within = seconds % BREATH
    # Before the first one it is there already, and shows where to begin.
    comes = within / _TURN if seconds >= BREATH else 1.0
    seen = min(1.0, comes, (BREATH - within) / _TURN)
    if within < IN:
        return Place(0, within / BREATH, _risen(within / IN), seen)
    return Place(1, within / BREATH, 1 - _risen((within - IN) / OUT), seen)


def _risen(share: float) -> float:
    return (1 - math.cos(math.pi * share)) / 2


def step(seconds: float) -> float:
    """What is shown where less motion is wanted: the middle of the second that one is in.

    So the dot stands still for a second at a time, one sees how many are left of this way, and
    it never reaches over the edge of the screen.
    """

    return math.floor(seconds) + 0.5


def left(seconds: float) -> str:
    """How long it goes on, so many seconds after the first breath. Another word a minute is
    enough: nobody is to count along."""

    minutes = math.ceil((LASTS - max(0.0, seconds)) / 60)
    return f"About {count(minutes, 'minute')} left." if minutes > 1 else "Less than a minute left."


def about_the_pulse(before: float | None, after: float | None) -> str:
    """What it was and what it is, and no word on whether that is good. If one of them is
    missing, there is nothing to say."""

    if before is None or after is None:
        return ""
    if abs(after - before) < _WITHIN:
        return f"Your pulse stayed at about {round((before + after) / 2)} a minute."
    return f"Your pulse went from {round(before)} to {round(after)} a minute."
