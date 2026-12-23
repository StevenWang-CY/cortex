"""Somebody's own breath as it happens, for a line beside the one to follow.

For each fifteenth of a second there is one height, about 1 at the top of a breath and -1 at
the bottom, measured by the last breaths, or nothing if it cannot be seen. A line that shows
something else than breathing is worse than none. So it is not there while somebody moves,
while there is only trembling, and until one breath has been seen.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from cortex.services.camera.answers import Point
from cortex.services.camera.chest import Coarse
from cortex.services.camera.waves import Array

PACE = 15.0
"""Heights a second."""
SMOOTH = 3
"""So many of them are averaged. Each belongs to the moment in their middle."""
HOLE = 1.0
"""Seconds without a picture. After that nobody knows where in a breath it goes on."""

CALM = 25.0
"""Seconds. The picture that each one is compared with is the mean of about so many. It
follows a slow change of the light or the posture, and hardly a breath of ten seconds."""
LAST = 15.0
"""Seconds. The highest and the lowest of these are the top and the bottom."""
LEARN = 5.0
"""Seconds that have to be seen before the first height, and again after a movement."""

JUMP = 1.2
"""Nobody breathes in by more than this, measured by the last breaths, in a quarter of a
second. It is the body that has moved."""
TREMBLE = 2.0
"""How much stronger the slow part of the movement has to be than the quick one."""
WAY = 0.3
"""A breath goes from above this to below its opposite. If that has not happened twice in
the last seconds, the light changes or somebody slowly sinks down."""
LEAST = 0.02
"""Rows, a sixth of a pixel: half a breath. A wall seems to move by as much."""
FARTHEST = 1.5


class Breath:
    """One chest, from the first picture to the last."""

    def __init__(self) -> None:
        self._begin: float | None = None
        self._last = -np.inf
        self._slot = 0
        self._pictures: list[Coarse] = []
        self._times: list[float] = []
        self._new: list[Point] = []
        self._scale = 0.0
        """Half a breath, in rows. The person stays the same after a movement."""
        self._mean: Array | None = None
        """The picture with which each one is compared, since ``_from``."""
        self._weights: Array = np.zeros(0)
        self._from = self._before = self._weighed = -np.inf
        self._moments: deque[float] = deque(maxlen=SMOOTH)
        self._raw: deque[float] = deque(maxlen=SMOOTH)
        self._heights: deque[float] = deque(maxlen=int(LAST * PACE))

    def add(self, at: float, picture: Coarse | None) -> None:
        """Take the picture of the chest at one moment. ``None``: there is none."""

        if self._begin is None or not 0 <= at - self._last <= HOLE:
            self._pictures, self._times = [], []
            self._begin, self._slot = at, 0
            self._start_anew()
        self._last = at
        # The frames that come in a fifteenth of a second are put together. It is over with
        # the last one that can belong to it, and not only with the first of the next.
        place = (at - self._begin) * PACE
        slot = int(np.ceil(place - 0.25))
        if slot > self._slot:
            self._close()
            self._slot = slot
        self._times.append(at)
        if picture is not None:
            self._pictures.append(picture)
        if place >= self._slot - 0.25:
            self._close()

    def points(self) -> tuple[Point, ...]:
        """Those that nobody has asked for yet."""

        new, self._new = self._new, []
        return tuple(new)

    # -- one height --------------------------------------------------------

    def _close(self) -> None:
        """This fifteenth of a second is over."""

        if not self._times:
            return
        at = sum(self._times) / len(self._times)
        pictures = [p for p in self._pictures if p.shape == self._pictures[-1].shape]
        self._pictures, self._times = [], []
        if not pictures:
            self._start_anew()
            self._new.append(Point(at, None))
            return
        height = self._raise(at, np.mean(np.asarray(pictures, float), axis=0))
        self._moments.append(at)
        if len(self._moments) > SMOOTH // 2:
            self._new.append(Point(self._moments[-1 - SMOOTH // 2], height))

    def _raise(self, at: float, picture: Array) -> float | None:
        if self._mean is None or self._mean.shape != picture.shape:
            self._start_anew()
            self._mean, self._from, self._before = picture.copy(), at, at
        gone, self._before = at - self._before, at
        age = at - self._from
        if age > 0:
            self._mean += min(1.0, gone / min(CALM, age)) * (picture - self._mean)
        if at - self._weighed >= 1.0:
            self._weights, self._weighed = _weights(self._mean), at
        self._raw.append(float(self._weights @ (picture - self._mean).ravel()))
        self._heights.append(sum(self._raw) / len(self._raw))
        return self._drawn(at)

    def _drawn(self, at: float) -> float | None:
        """The last height as it is drawn, if it is one of a breath."""

        h = np.array(self._heights)
        if self._scale and len(h) > 4 and abs(h[-1] - h[-5]) > JUMP * self._scale:
            self._start_anew()
            return None
        if at - self._from < LEARN:
            return None
        low, high = np.percentile(h, [5, 95])
        half, middle = (high - low) / 2, (high + low) / 2
        if half < LEAST or not _breathes((h - middle) / half, whole=len(h) >= 0.8 * LAST * PACE):
            return None
        self._scale = half if not self._scale else self._scale + 0.1 * (half - self._scale)
        return round(float(np.clip((h[-1] - middle) / half, -FARTHEST, FARTHEST)), 3)

    def _start_anew(self) -> None:
        self._mean = None
        self._from = self._before = self._weighed = -np.inf
        self._moments.clear()
        self._raw.clear()
        self._heights.clear()


def _weights(mean: Array) -> Array:
    """What each place counts for how far the picture has gone up.

    If it goes up, every place takes the grey of the one below. If it goes sideways, if the
    light or the exposure changes, the change looks different, and that part is left out.
    """

    down, across = np.gradient(mean)
    looks = np.stack([down.ravel(), across.ravel(), mean.ravel(), np.ones(mean.size)], 1)
    square = looks.T @ looks
    square += np.eye(4) * 1e-9 * np.trace(square)
    return np.asarray(np.linalg.solve(square, looks.T)[0])


def _breathes(z: Array, whole: bool) -> bool:
    """Whether this goes up and down as a chest does. ``z`` lies between about -1 and 1."""

    n = int(PACE)
    slow = np.convolve(z, np.ones(n) / n, "valid")
    quick = z[n // 2 : n // 2 + len(slow)] - slow
    if slow.std() < TREMBLE * quick.std():
        return False
    side = np.sign(z[np.abs(z) > WAY])
    ways = int(np.count_nonzero(np.diff(side)))
    return ways >= 2 or not whole
