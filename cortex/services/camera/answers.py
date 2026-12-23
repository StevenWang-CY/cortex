"""What the camera can answer, and how it says that it cannot.

Nothing here needs numpy or macOS, so whoever only wants to speak of an answer can
import it for next to nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

There = Literal["there", "away", "cannot tell"]
"""Whether somebody is in front of the camera. ``there``: also if they look elsewhere."""

Why = Literal["too dark", "you moved", "too short", "no face", "no shoulders", "not sure"]
"""Why a value is missing. Whoever shows it makes a sentence of it."""


@dataclass(frozen=True, slots=True)
class Value:
    """So many a minute."""

    value: float
    sure: float
    """From 0 to 1. Of the pulse: how likely it is that the truth is within five. Of
    breathing: how much of the movement keeps to this one rhythm."""


@dataclass(frozen=True, slots=True)
class Nothing:
    why: Why


@dataclass(frozen=True, slots=True)
class Reading:
    """All that is left of a look."""

    rate: Value | Nothing
    """Of the pulse."""
    breathing: Value | Nothing
    witnessed: bool = False
    """Whether an earlier look has said about the same of the pulse. Of somebody who can hardly
    be read, a rate comes seldom, and then it is wrong too often. So the first one is only a
    first one, however sure it is."""


@dataclass(frozen=True, slots=True)
class Point:
    """How far somebody had breathed in at one moment."""

    at: float
    """Seconds of ``Clock.continuous_ns``, on the clock that :class:`Camera` was given."""
    height: float | None
    """About 1 at the top of a breath and -1 at the bottom, measured by the last ones. A
    deeper one goes further, up to 1.5. ``None``: it cannot be seen."""


@dataclass(frozen=True, slots=True)
class Moment:
    """What is told five times a second to somebody who watches their own breath."""

    points: tuple[Point, ...]
    pulse: Value | None
    """The last one that was sure and that another bears out. ``None``: there has not been one
    yet, and before a minute and a half there never is."""


@dataclass(frozen=True, slots=True)
class Followed:
    """What is left when somebody has stopped breathing along."""

    before: Value | Nothing
    """The pulse at the beginning: the first time that it was sure and another bears it out."""
    after: Value | Nothing
    """The pulse at the end: the last time, from other seconds than the first."""
    ended: str = ""
    """Why it ended early, as a sentence, if neither the person nor the time ended it."""


class Refused(Exception):
    """The camera was not opened, or was closed before there was an answer.

    ``why`` is a sentence for the person.
    """

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why
