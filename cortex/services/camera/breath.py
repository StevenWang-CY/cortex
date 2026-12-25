"""Somebody's own breath as it happens, for a line beside the one to follow.

For each fifteenth of a second there is one height, about 1 at the top of a breath and -1 at
the bottom, measured by the last breaths, or nothing if it cannot be seen. A line that shows
something else than breathing is worse than none. So it is not there until one breath has
been seen, while somebody moves, and while they hold their breath.

Every breath is measured by the usual one of this person, which is remembered from the first
to the last picture. So a sigh does not make those after it small, and a body that only sways
does not seem to breathe.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from cortex.services.camera.answers import Point
from cortex.services.camera.chest import Coarse
from cortex.services.camera.waves import Array

HEIGHTS = 15.0
"""A second."""
SMOOTH = 3
"""So many of them are averaged. Each belongs to the moment in their middle."""
GAP = 1.0
"""Seconds without a picture. After that nobody knows where in a breath it goes on."""
REFERENCE = 25.0
"""Seconds. The picture that each one is compared with is the mean of about so many. It
follows the light and the posture."""

LEAST = 0.1
"""Rows, not quite a pixel, from the bottom of a breath to its top. A body sways by more than
half of that."""
CLEAR = 5.0
"""A breath also has to be so many times as large as the trembling from height to height."""
BACK = 0.3
"""A breath has turned when the chest has gone back by so much of its usual way."""
WAYS, KNOWN, ENDS = 7, 5, 3
"""The usual way is the middle one of the last seven, and counts as known after five. The top
is the middle one of the last three tops, and the bottom of the last three bottoms."""

STILL = 8.0
"""Seconds. If the chest has moved by less than ``HELD`` of its usual way in so many, somebody
holds their breath, and the line is there again when it has moved by ``AGAIN`` of it."""
HELD, AGAIN = 0.33, 0.5
FORGET = 40.0
"""Seconds. Nobody holds their breath for so long. Then their breaths have become smaller, and
what is usual is learned anew."""

JUMP, FAST = 0.6, 0.4
"""Nobody breathes so much of their usual way in a quarter of a second, or so many rows while it
is not known. It is the body that has moved."""
REST = 0.7
"""Seconds after that in which it comes to rest."""
OUTSIDE, STRAYS = 2.0, 3.0
"""So far outside of a breath, for so many seconds, is somebody who has sat up slowly."""
FARTHEST = 1.5
"""A deeper breath is drawn as high as this."""
GLIDE = 1.5
"""Seconds in which the line gets used to what a new breath says about the top and the bottom."""


class Breath:
    """One person's chest, from the first picture to the last."""

    def __init__(self) -> None:
        self._begin: float | None = None
        self._last = -np.inf
        self._slot = 0
        self._pictures: list[Coarse] = []
        self._times: list[float] = []
        self._moments: deque[float] = deque(maxlen=SMOOTH)
        self._new: list[Point] = []
        self._ways: deque[float] = deque(maxlen=WAYS)
        self._trembles: deque[float] = deque(maxlen=int(10 * HEIGHTS))
        self._seat: _Seat | None = None

    def add(self, at: float, picture: Coarse | None) -> None:
        """Take the picture of the chest at one moment. ``None``: there is none."""

        if self._begin is None or not 0 <= at - self._last <= GAP:
            self._pictures, self._times = [], []
            self._begin, self._slot = at, 0
            self._has_moved()
        self._last = at
        # The frames that come in a fifteenth of a second are put together. It is over with
        # the last one that can belong to it, and not only with the first of the next.
        place = (at - self._begin) * HEIGHTS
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
            self._has_moved()
            self._new.append(Point(at, None))
            return
        height = self._drawn(at, np.mean(np.asarray(pictures, float), axis=0))
        self._moments.append(at)
        if len(self._moments) > SMOOTH // 2:
            self._new.append(Point(self._moments[-1 - SMOOTH // 2], height))

    def _drawn(self, at: float, picture: Array) -> float | None:
        """How high the chest is now as it is drawn, if this is a breath."""

        if self._seat is None or self._seat.chest.mean.shape != picture.shape:
            self._has_moved()
            self._seat = _Seat(at, picture)
        seat, way = self._seat, self._way
        height = seat.height(at, picture)
        h = seat.heights
        if len(h) > 2 * SMOOTH:
            # Of three that have no picture in common. A steady movement leaves nothing.
            self._trembles.append(abs(h[-1] - 2 * h[-1 - SMOOTH] + h[-1 - 2 * SMOOTH]))
        if len(self._trembles) < HEIGHTS:
            return None
        trembles = float(np.median(self._trembles)) / 1.65  # a standard deviation, from three
        fast = max(JUMP * way if way else FAST, 8 * trembles)
        before = h[-5] if len(h) > 4 else None
        if (before is not None and abs(height - before) > fast) or seat.is_left(at):
            self._has_moved()
            return None
        if before is None or at - seat.since < REST:
            return None
        least = max(LEAST, CLEAR * trembles)
        known = len(self._ways) >= KNOWN
        # It is asked where the chest was a moment ago, for by now it would be known if the
        # body had moved there.
        gone = seat.turn(at, before, max(least, BACK * way if known else 0.0))
        if gone is not None:
            self._ways.append(gone)
        if at - seat.turned > FORGET:
            self._ways.clear()
            self._has_moved()
            return None
        way = self._way
        if way < least or not (seat.tops or seat.bottoms):
            return None
        place = seat.place(at, height, way)
        return None if seat.is_held(way) else round(float(np.clip(place, -FARTHEST, FARTHEST)), 3)

    @property
    def _way(self) -> float:
        """From the bottom to the top of a usual breath, in rows. 0: nobody knows yet."""

        return float(np.median(self._ways)) if self._ways else 0.0

    def _has_moved(self) -> None:
        """Nobody knows where in a breath it goes on. But it is the same person."""

        self._seat = None
        self._moments.clear()


class _Seat:
    """How somebody sits, until they move: how high the chest is, and where it has turned."""

    def __init__(self, at: float, picture: Array) -> None:
        self.since = at
        self.chest = _Height(at, picture)
        self.heights: deque[float] = deque(maxlen=int(STILL * HEIGHTS))
        self.tops: deque[float] = deque(maxlen=ENDS)
        self.bottoms: deque[float] = deque(maxlen=ENDS)
        self.turned = np.inf
        """When the last of them was noticed."""
        self._raw: deque[float] = deque(maxlen=SMOOTH)
        self._rises: bool | None = None
        """Whether the chest goes up. ``None``: it has not moved enough to say so."""
        self._low, self._high = np.inf, -np.inf
        self._from = self._end = 0.0
        """Where it has turned the last time, and how far it has come since."""
        self._way: float | None = None
        self._middle: float | None = None
        """Of a breath, as the line is drawn."""
        self._outside_since: float | None = None
        self._held = False

    def height(self, at: float, picture: Array) -> float:
        """How high the chest is now, in rows, counted from where it was at the beginning."""

        self._raw.append(self.chest.of(at, picture))
        self.heights.append(sum(self._raw) / len(self._raw))
        return self.heights[-1]

    def turn(self, at: float, height: float, enough: float) -> float | None:
        """If the chest has gone back by ``enough``, it has passed a top or a bottom. Then this
        is how far it had come from the one before. Of the first one nobody knows that."""

        if self._rises is None:
            self._low, self._high = min(self._low, height), max(self._high, height)
            if self._high - self._low > enough:
                self._rises = height - self._low > self._high - height
                self._from = self._low if self._rises else self._high
                self._end, self.turned = height, at
            return None
        sign = 1 if self._rises else -1
        if sign * (height - self._end) > 0:
            self._end = height
        elif sign * (self._end - height) > enough:
            gone = abs(self._end - self._from) if self.tops or self.bottoms else None
            (self.tops if self._rises else self.bottoms).append(self._end)
            self._from, self._end, self.turned = self._end, height, at
            self._rises = not self._rises
            return gone
        return None

    def place(self, at: float, height: float, way: float) -> float:
        """Where this is in a breath, from about -1 to 1. What a new top or bottom says about
        its way and its middle counts a little at a time, or the line would jump."""

        self._way = _nearer(self._way, way)
        middles = [
            float(np.median(some)) + side * self._way / 2
            for some, side in ((self.tops, -1), (self.bottoms, 1)) if some
        ]
        self._middle = _nearer(self._middle, sum(middles) / len(middles))
        place = 2 * (height - self._middle) / self._way
        if abs(place) <= OUTSIDE:
            self._outside_since = None
        elif self._outside_since is None:
            self._outside_since = at
        return place

    def is_left(self, at: float) -> bool:
        """Whether the chest has been outside of any breath for too long."""

        return self._outside_since is not None and at - self._outside_since > STRAYS

    def is_held(self, way: float) -> bool:
        """Whether the chest has hardly moved in the last seconds."""

        moved = max(self.heights) - min(self.heights)
        self._held = moved < (AGAIN if self._held else HELD) * way
        return self._held


class _Height:
    """How far the picture of a chest has gone up.

    It is compared with a mean that follows the light and the posture. What the mean itself
    has gone up is added, so somebody who holds their breath does not seem to sink.
    """

    def __init__(self, at: float, picture: Array) -> None:
        self._since = self._before = at
        self.mean = picture.copy()
        self._weights = _weights(self.mean)
        self._weighed = at
        self._base = 0.0

    def of(self, at: float, picture: Array) -> float:
        gone, age = at - self._before, at - self._since
        self._before = at
        apart = (picture - self.mean).ravel()
        if at - self._weighed >= 1.0:
            weights, self._weighed = _weights(self.mean), at
            self._base += float((self._weights - weights) @ apart)
            self._weights = weights
        up = float(self._weights @ apart)
        height = self._base + up
        if age > 0:
            share = min(1.0, gone / min(REFERENCE, age))
            self.mean += share * (picture - self.mean)
            self._base += share * up
        return height


def _nearer(now: float | None, wanted: float) -> float:
    """One step on the way from what is drawn to what is known."""

    return wanted if now is None else now + (wanted - now) / (HEIGHTS * GLIDE)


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
