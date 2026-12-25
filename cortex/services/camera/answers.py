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


@dataclass(frozen=True, slots=True)
class Lids:
    """What the eyelids did in a few seconds."""

    seconds: float
    """For so long it could be told,"""
    closed: float
    """and for so many of these they were closed, blinks and all."""


@dataclass(frozen=True, slots=True)
class Seen:
    """What a few seconds of somebody at work have told. A share is one of the time that was looked
    at, and what could not be seen is ``None``."""

    at: float
    """When they were over, in seconds of ``Clock.continuous_ns``."""
    seconds: float
    """For so long it was looked."""
    there: float | None
    """For what share there was somebody, close enough to sit at this Mac. ``None`` if nobody was
    to be seen and it was too dark to say that nobody is there."""
    way: tuple[float, float] | None = None
    """Which way their face was turned: to the side and down, as :func:`~.eyes.way` counts it."""
    lids: Lids | None = None
    """What their eyelids did, if that could be told: not of a face turned far down or aside."""
    open_eye: float | None = None
    """This person's own open eye before this camera, for the next time that it opens."""
    pulse: Value | None = None
    """What the last minute has told, if it was read anew and is sure."""
    heard: Value | None = None
    """The likeliest rate of the same minute, however unsure. By itself it says nothing.
    :func:`~.minutes.of_five` asks what many of them say together."""
    breathing: Value | None = None
    crowded: bool = False
    """There were two of about the same size, and nobody knows whose face it was."""


Outline = tuple[tuple[int, int], ...]
"""The points of a face at one moment, in pixels of a picture of 640 x 480: right and down. That is
all of a picture that anybody is ever shown."""


class Refused(Exception):
    """The camera was not opened, or was closed before there was an answer.

    ``why`` is a sentence for the person.
    """

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why
