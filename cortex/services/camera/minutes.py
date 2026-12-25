"""One rate of the pulse for five minutes, from everything that was read in them.

A single reading has to be very sure before anybody is told of it, and of somebody whose head moves
hardly any is. Over five minutes that is not needed: what is no pulse says something else every time,
and a pulse says the same. So here every reading speaks, the unsure ones as well, each by how sure it
is, and only what they say together is asked whether it is sure enough.

A median of the sure ones was less often right than one of them alone, because one that is sure and
wrong makes five minutes. ``docs/research/camera-qualification.md`` has the numbers.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from cortex.services.camera.answers import Value
from cortex.services.camera.pulse import RATES, USUAL

NEW = 1 / 6
"""So much of a reading counts: of its sixty seconds the one before has seen fifty."""
AROUND = 4.0
"""Beats a minute. So far a minute may lie from the mean of its five, and a reading from its minute.
Of 55 hearts at a computer the first is 3.4."""
AT_MOST = 0.95
"""No reading counts as surer than this. One that is wrong may be as sure as any."""
NEAR = 5.0
"""The five minutes are right if the truth is no more than so many beats away."""
ENOUGH = 0.92
"""So sure of that they have to be. Chosen with forty-two people at the wheel of a simulator."""
MOST, BESIDE = 0.6, 8.0
"""So much of all the sureness has to lie within so many beats of what is told. If one camp says
seventy and one as large a hundred and fifty, the first would win by being usual."""
_EXPECTED = USUAL / USUAL.sum()
_WRONG = 0.5 * _EXPECTED + 0.5 / len(RATES)
"""Where a reading falls that is wrong: half of them anywhere. If they were expected where hearts beat,
a few that agree on a hundred and fifty would weigh more than as many that agree on seventy."""


def of_five(readings: Sequence[Value]) -> Value | None:
    """For five minutes in which the camera was open. Twelve readings that agree are enough if each is
    sure, and seventeen if none is, so less than two and a half minutes say nothing."""

    if not readings:
        return None
    said = np.array([[each.value, min(each.sure, AT_MOST)] for each in readings])
    there = np.exp(-0.5 * ((RATES[None] - said[:, :1]) / AROUND) ** 2)
    there /= there.sum(1, keepdims=True)
    sure = said[:, 1:]
    says = NEW * np.log(sure * there / _WRONG + 1 - sure).sum(0)
    likely = _EXPECTED * np.exp(says - says.max())
    likely /= likely.sum()
    inside = np.abs(RATES[:, None] - RATES[None]) <= NEAR
    here = likely * inside[int(np.argmax(inside @ likely))]
    rate = float(here @ RATES / here.sum())
    sureness = float(likely[np.abs(RATES - rate) <= NEAR].sum())
    for_it = said[np.abs(said[:, 0] - rate) <= BESIDE, 1].sum()
    if sureness < ENOUGH or for_it < MOST * said[:, 1].sum():
        return None
    return Value(rate, min(sureness, 1.0))


__all__ = ["of_five"]
