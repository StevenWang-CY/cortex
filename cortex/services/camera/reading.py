"""What a look has told: the rate of the pulse and of breathing, or why not.

Numbers in, numbers out. This module knows nothing of cameras, clocks or files. It is given
what is left of the frames after the pictures themselves have been let go.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cortex.services.camera import chest, pulse
from cortex.services.camera.answers import Nothing, Reading, Value
from cortex.services.camera.waves import Array, even, seconds_seen

PULSE_NEEDS, BREATHING_NEEDS = 40.0, 55.0
"""Seconds. In less time too many of the sure ones are wrong."""
ABOUT = 0.5
"""Seconds. Forty seconds of frames are never exactly forty seconds."""
SURE, SURE_IF_MOVING = 0.75, 0.9
"""With 0.7 three times as many looks that hold no pulse would be given one."""
STILL = 0.012
"""Of the face's width. A head that moves by more than this at the pace of a heart is not
still. Of people who were told to sit still one in twenty moves so much. Then more is asked
of the pulse: the doubt is worked out for noise, and movement is worse than noise."""
IN_TIME = 0.4
"""If so much of what the head moves is at the rate that was found, or at the half or the
double of it, then the head has been read and not the heart. Of a head that only trembles it
is a sixth."""
SURE_BREATHING = 0.7
"""Of what the chest moves so much has to keep to one rhythm."""
SLOW = 0.3
"""If so much of the speed of the chest is slower than nine breaths a minute, somebody breathes
slowly. Of people who breathed as they liked it was one minute in a hundred."""
ON_ONE_LINE = 0.45
"""The heart of somebody who breathes slowly has to lie so much on one line, once its swing is
turned back. Otherwise it still swings, and its turning point is not its rate."""

DARK = 45.0
"""Of 255, the whole picture and not the face. A camera brings a room to about 105 if it can.
This is a sixth of that light, and whoever cannot be read then may put it down to it."""


@dataclass(frozen=True, slots=True)
class Trace:
    """What is left of the frames in which somebody was followed."""

    times: Array
    """Seconds, rising. There may be holes, in which they looked away."""
    cells: Array
    """The colours of the skin at these times, (n, 58, 3),"""
    beside: Array
    """and of what is beside the head, (n, 12, 3)."""
    seen: Array
    """When it was looked where the head is,"""
    head: Array
    """and where it was, and how wide the face: (m, 3), in pixels."""
    rises: Array | None
    """How far the chest went up in each fifth of a second, or not a number if nobody has seen
    it. ``None``: it is not in the picture."""
    light: float
    """The mean grey of the picture."""

    @property
    def seconds(self) -> float:
        """How long they were seen."""

        return seconds_seen(self.times)


def read(trace: Trace) -> Reading:
    return Reading(rate_of_pulse(trace), rate_of_breathing(trace))


def rate_of_pulse(trace: Trace, *, breathing_slowly: bool = False) -> Value | Nothing:
    """The mean rate. ``breathing_slowly``: they have been asked to breathe six times a minute.
    That counts if the chest does not tell."""

    if trace.seconds < PULSE_NEEDS - ABOUT:
        return Nothing("too short")
    heard, still = _heard(trace, breathing_slowly)
    if heard is not None and is_sure(heard, still):
        return heard
    if trace.light < DARK:
        return Nothing("too dark")
    return Nothing("not sure" if still else "you moved")


def pulse_at_work(trace: Trace) -> tuple[Value | None, Value | None]:
    """The likeliest rate, however unsure, for whoever puts many of them together
    (:mod:`~.minutes`), and the same once more if it is sure by itself. The first is ``None`` if
    there is too little, or if no heart has such a rhythm."""

    if trace.seconds < PULSE_NEEDS - ABOUT:
        return None, None
    heard, still = _heard(trace, breathing_slowly=False)
    return heard, heard if heard is not None and is_sure(heard, still) else None


def is_sure(heard: Value, still: bool) -> bool:
    return heard.sure >= (SURE if still else SURE_IF_MOVING)


def _heard(trace: Trace, breathing_slowly: bool) -> tuple[Value | None, bool]:
    """The likeliest rate, and whether they held still. It is none if the rhythm is that of a
    machine, of the wall behind them or of their head, or an overtone."""

    cells = evenly(trace.times, trace.cells)
    signal = pulse.wave(cells)
    breaths = _slow_breaths(trace.rises, np.arange(len(signal)) / pulse.FS, breathing_slowly)
    if breaths is not None:
        signal = pulse.without_the_swing(signal, breaths)
    found = pulse.rate(signal)
    moved, in_time = pulse.movement(trace.seen, trace.head, found)
    is_none = (
        in_time > IN_TIME
        or pulse.regular_as_a_machine(signal, found)
        or pulse.beats_beside(signal, evenly(trace.times, trace.beside), found)
        or pulse.is_an_overtone(cells, found)
        or (breaths is not None and pulse.on_one_line(signal, found) < ON_ONE_LINE)
    )
    return None if is_none else Value(found.per_minute, found.sure), moved <= STILL


def _slow_breaths(
    rises: Array | None, at: Array, asked: bool
) -> NDArray[np.complex128] | None:
    """The breaths with which the heart may have swung far, as things that turn. ``None``:
    they breathe as usual, and then it does not."""

    enough = rises is not None and np.isfinite(rises).sum() >= PULSE_NEEDS * chest.FIFTHS / 2
    if rises is not None and enough and chest.moves(rises):
        return chest.turning(rises, at) if chest.slow_share(rises) > SLOW else None
    return pulse.guessed(at) if asked else None


def rate_of_breathing(trace: Trace) -> Value | Nothing:
    if trace.rises is None:
        return Nothing("no shoulders")
    if np.isfinite(trace.rises).sum() < (BREATHING_NEEDS - ABOUT) * chest.FIFTHS:
        return Nothing("too short")
    rate, sure = chest.breathing(trace.rises)
    if sure >= SURE_BREATHING:
        return Value(rate, sure)
    return Nothing("too dark" if trace.light < DARK else "not sure")


def evenly(times: Array, cells: Array) -> Array:
    """The colours at an even pace, whatever the pace of the camera.

    First at twice the pace that is needed, then the mean of two. So nothing is lost of a
    camera that knows no slower pace than thirty.
    """

    x = even(times, np.asarray(cells, float), 2 * pulse.FS)
    return np.asarray(x[: len(x) // 2 * 2].reshape(-1, 2, *x.shape[1:]).mean(1))
