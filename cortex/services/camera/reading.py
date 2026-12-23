"""What a look has told: the rate of the pulse and of breathing, or why not.

Numbers in, numbers out. This module knows nothing of cameras, clocks or files. It is given
what is left of the frames after the pictures themselves have been let go.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from cortex.services.camera import chest, pulse
from cortex.services.camera.answers import Nothing, Reading, Value
from cortex.services.camera.waves import Array, even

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

DARK = 45.0
"""Of 255, the whole picture and not the face. A camera brings a room to about 105 if it can.
This is a sixth of that light, and whoever cannot be read then may put it down to it."""


@dataclass(frozen=True, slots=True)
class Trace:
    """What is left of the frames of one stretch without a break."""

    times: Array
    """Seconds, rising."""
    cells: Array
    """The colours of the skin at these times, (n, 58, 3),"""
    beside: Array
    """and of what is beside the head, (n, 12, 3)."""
    seen: Array
    """When the points of the face were seen,"""
    points: Array
    """and where they were, (m, 76, 2) in pixels."""
    rises: Array | None
    """How far the chest went up in each fifth of a second. ``None``: it is not in the
    picture."""
    light: float
    """The mean grey of the picture."""

    @property
    def seconds(self) -> float:
        return float(self.times[-1] - self.times[0]) if len(self.times) else 0.0


def read(trace: Trace) -> Reading:
    return Reading(rate_of_pulse(trace), rate_of_breathing(trace))


def rate_of_pulse(trace: Trace, *, breathing_slowly: bool = False) -> Value | Nothing:
    """The mean rate. ``breathing_slowly``: they breathe about six times a minute, and their
    heart may swing far with it."""

    if trace.seconds < PULSE_NEEDS - ABOUT:
        return Nothing("too short")
    signal = pulse.wave(evenly(trace.times, trace.cells))
    if breathing_slowly:
        signal = pulse.without_the_swing(signal)
    found = pulse.rate(signal)
    moved, in_time = pulse.movement(trace.seen, trace.points, found)
    still = moved <= STILL
    if (
        found.sure >= (SURE if still else SURE_IF_MOVING)
        and in_time <= IN_TIME
        and not pulse.regular_as_a_machine(signal, found)
        and not pulse.beats_beside(signal, evenly(trace.times, trace.beside), found)
    ):
        return Value(found.per_minute, found.sure)
    if trace.light < DARK:
        return Nothing("too dark")
    return Nothing("not sure" if still else "you moved")


def rate_of_breathing(trace: Trace) -> Value | Nothing:
    if trace.rises is None:
        return Nothing("no shoulders")
    if len(trace.rises) < (BREATHING_NEEDS - ABOUT) * chest.FS:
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
