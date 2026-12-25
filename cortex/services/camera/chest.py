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

FIFTHS = 5.0
"""How often in a second it is asked how far the chest has gone up."""
SLOWEST, FASTEST = 0.15, 0.5
"""Hertz: from 9 to 30 breaths a minute. No other rate is told."""
BEYOND = 0.1, 0.6
"""Hertz. It is looked a little further than that. So of somebody who breathes just outside of
it nothing is said, and not the edge."""
SWAYING = 0.05
"""Hertz, three times a minute."""
BREATH = 0.03, 0.35
"""Hertz: what is left of the chest's way when it is asked whether the heart follows it."""
QUICKER = 1.2, 2.4
"""Hertz. There no chest moves, and what is seen is the grain of the picture."""
MOVES = 5.0
"""How many times more a chest that is seen to breathe moves at the pace of a breath than at
any that is quicker. Of 100 minutes of people who sat there it was 14 times and more in 99, and
of grain alone it is once."""


class Chest:
    """How far the picture has gone up from each fifth of a second to the next."""

    def __init__(self) -> None:
        self._begin = 0.0
        self._at = 0
        self._sum: Array | None = None
        self._count = 0
        self._last: Array | None = None
        self.rises: list[float] = []
        """For each fifth of a second how far it is above the one before, in rows. Not a
        number: nobody has seen it."""
        self._gone = 0
        """So many before the first of them have been let go."""

    def add(self, at: float, picture: Coarse) -> None:
        if self._sum is None:
            self._begin, self._sum = at, np.zeros(picture.shape)
        fifth = int((at - self._begin) * FIFTHS)
        if fifth != self._at:
            mean = self._sum / self._count
            self.rises.append(np.nan if self._last is None else rise(self._last, mean))
            unseen = fifth - self._at - 1
            self.rises += [np.nan] * unseen
            # Where a chest has gone in more than a second is no breath.
            self._last = mean if unseen < FIFTHS else None
            self._sum, self._count, self._at = np.zeros(picture.shape), 0, fifth
        self._sum += picture
        self._count += 1

    def since(self, at: float) -> Array:
        """Those from this moment on."""

        return np.array(self.rises[self._place(at) :])

    def forget(self, until: float) -> None:
        """Nobody asks any more for what was before this moment."""

        old = self._place(until)
        del self.rises[:old]
        self._gone += old

    def _place(self, at: float) -> int:
        first = int(np.ceil((at - self._begin) * FIFTHS)) - self._gone
        return min(max(0, first), len(self.rises))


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

    f, fast = _speed(rises)
    far = fast / np.maximum(f, SWAYING) ** 2
    looked_at = np.where((f >= BEYOND[0]) & (f <= BEYOND[1]), fast, 0.0)
    top = float(f[int(np.argmax(looked_at))])
    near = np.abs(f - top) <= max(0.03, 1.2 * FIFTHS / len(rises))
    slower = (f >= SWAYING) & (f < SLOWEST) & ~near
    if not SLOWEST <= top <= FASTEST or far[slower].sum() > far[near].sum():
        return 60 * top, 0.0
    inside = np.where((f >= SLOWEST) & (f <= FASTEST), fast, 0.0)
    return 60 * top, float(inside[near].sum() / max(inside.sum(), 1e-30))


def moves(rises: Array) -> bool:
    """Whether the chest goes up and down, or only the picture trembles, at every pace alike."""

    f, fast = _speed(rises)
    far = fast / np.sin(np.pi * np.maximum(f, SWAYING) / FIFTHS) ** 2
    breath = far[(f >= SWAYING) & (f <= BEYOND[1])].mean()
    grain = np.median(far[(f >= QUICKER[0]) & (f <= QUICKER[1])]) / np.log(2)
    return bool(breath > MOVES * grain)


def slow_share(rises: Array) -> float:
    """How much of the speed of the chest is slower than nine breaths a minute."""

    f, fast = _speed(rises)
    all_ = fast[(f >= SWAYING) & (f <= BEYOND[1])].sum()
    return float(fast[(f >= SWAYING) & (f < SLOWEST)].sum() / max(all_, 1e-30))


def turning(rises: Array, at: Array) -> NDArray[np.complex128]:
    """The breath as something that turns, at these seconds after the first rise.

    The real part is how high the chest is, about 1 at the top and -1 at the bottom, and the
    imaginary part the same a quarter of a breath later.
    """

    height = np.interp(at, (np.arange(len(rises)) + 0.5) / FIFTHS, np.cumsum(np.nan_to_num(rises)))
    height -= np.polyval(np.polyfit(at, height, 1), at)
    n = len(at)
    f = np.fft.fftfreq(3 * n, at[1] - at[0])
    # Turned over at both ends, so that they do not ring.
    all_ = np.fft.fft(np.concatenate([height[::-1], height, height[::-1]]))
    breath = np.fft.ifft(2 * all_ * ((f >= BREATH[0]) & (f <= BREATH[1])))[n : 2 * n]
    return np.asarray(breath / max(np.sqrt(2) * breath.real.std(), 1e-12))


def _speed(rises: Array) -> tuple[Array, Array]:
    """Frequencies, and how much of the speed lies at each. What nobody has seen counts as no
    movement."""

    known, size = np.nan_to_num(rises), int(600 * FIFTHS)
    moved = (known - known.mean()) * np.hanning(len(known))
    speed: Array = np.abs(np.fft.rfft(moved, size)) ** 2
    return np.asarray(np.fft.rfftfreq(size, 1 / FIFTHS), np.float64), speed
