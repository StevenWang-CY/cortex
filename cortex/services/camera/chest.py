"""How far the chest has moved, and how often somebody breathes.

Below the chin are the shoulders and the chest. They go up in the picture when somebody
breathes in, by one to four pixels. What is looked at is a coarse grey picture, one value
for 8 x 8 pixels, and all that is kept of it is one number for every fifth of a second.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from cortex.services.camera.waves import Array

Coarse = NDArray[np.float32]
"""Grey values, (rows, columns), the first row on top."""

FS = 5.0
SLOWEST, FASTEST = 0.15, 0.5
"""Hertz: from 9 to 30 breaths a minute."""
SWAYING = 0.05
"""Hertz, three times a minute."""


class Chest:
    """Adds up how far the picture has gone up, from one fifth of a second to the next."""

    def __init__(self) -> None:
        self._begin: float | None = None
        self._at = 0
        self._sum: Array = np.zeros(0)
        self._count = 0
        self._last: Array | None = None
        self.rises: list[float] = []
        """One for each fifth of a second, in rows. Nothing was seen: no rise."""

    def add(self, at: float, picture: Coarse) -> None:
        if self._begin is None:
            self._begin, self._sum = at, np.zeros(picture.shape)
        fifth = int((at - self._begin) * FS)
        if fifth != self._at:
            self._close()
            self.rises.extend([0.0] * (fifth - self._at - 1))
            self._at = fifth
        self._sum += picture
        self._count += 1

    def _close(self) -> None:
        if not self._count:
            return
        mean = self._sum / self._count
        if self._last is not None:
            self.rises.append(rise(self._last, mean))
        self._last, self._sum, self._count = mean, np.zeros(mean.shape), 0


def rise(before: Array, now: Array) -> float:
    """How many rows the picture has gone up between two moments.

    If it goes up by a little, every place takes the grey of the one just below it. So the
    change is the slope times the way, and the way is the least-squares answer.
    """

    slope = np.gradient(0.5 * (before + now), axis=0)
    change = now - before
    change = change - change.mean()
    return float((change * slope).sum() / ((slope**2).sum() + 1e-6))


def breathing(rises: Array) -> tuple[float, float]:
    """Breaths a minute, and how much of the movement keeps to this one rhythm.

    What is looked at is how fast the chest moves and not how far, for a back and a chair move
    far, but slowly. Somebody who breathes six times a minute also moves twelve and eighteen
    times, a little. So if the chest goes further below the slowest rate than at the one that
    was found, that one is worth nothing.
    """

    n, size = len(rises), int(600 * FS)
    f = np.fft.rfftfreq(size, 1 / FS)
    fast = np.abs(np.fft.rfft((rises - rises.mean()) * np.hanning(n), size)) ** 2
    far = fast / np.maximum(f, SWAYING) ** 2
    inside = np.where((f >= SLOWEST) & (f <= FASTEST), fast, 0.0)
    top = float(f[int(np.argmax(inside))])
    near = np.abs(f - top) <= max(0.03, 1.2 * FS / n)
    if far[(f >= SWAYING) & (f < SLOWEST) & ~near].sum() > far[near].sum():
        return 60 * top, 0.0
    return 60 * top, float(inside[near].sum() / max(inside.sum(), 1e-30))
