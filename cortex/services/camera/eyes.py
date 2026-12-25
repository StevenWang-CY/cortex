"""What the points of a face say besides where it is: which way it is turned, and what the lids do.

Everything is counted in distances between the eyes, so it is the same near the camera and
far from it, and also if somebody holds their head at a slant.

The lids are held against the same person's own open eye, a few minutes back: eyes differ by a
factor of two from one person to the next, and with the place of the camera. A lid says how it
stands and nothing else. Whoever looks down at a keyboard has lowered lids as well, so they are held
against the open eye of moments in which the head was held alike.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from cortex.services.camera.answers import Lids, Outline
from cortex.services.camera.skin import LEFT_EYE, NOSE_TIP, RIGHT_EYE
from cortex.services.camera.waves import Array

UPPER, LOWER, CORNERS = [4, 5, 11, 12], [2, 3, 9, 10], [0, 1, 7, 8]
"""The points in the middle of the upper lids, of the lower ones, and where the two meet."""
NOSE = 0.65
"""How far the tip of the nose stands out before the eyes, as Vision puts it. A face that is turned
aside has its eyes closer together, and this says by how much. Eight people of MCD-rPPG, each filmed
from three sides at once: 0.47 to 0.94."""

ASIDE = 0.6
"""Turned further to the side than this, about 45 degrees, the lids of the far eye cannot be told. Up to
there the lids do seen from the side what they do seen from the front."""
ALIKE = 0.15
"""With the face turned further down or up than this, about 15 degrees, the lids stand differently:
they follow the eyes to a keyboard or a phone. So the own open eye is that of the last minutes in
which the head was held alike, and is learned anew if somebody sits another way from now on."""
SMALL = 30.0
"""Pixels between the eyes. With fewer the lids are two pixels apart, or three."""

CLOSED, DEEP, FALLEN = 0.5, 0.4, 0.45
"""Of the own open eye. With a gap below the first the eye is closed: it passes this on its way down
and up again. If it stays so for longer than a blink, the gap has to be below the second on average,
and the upper lid must have come down by the third. Whoever looks down has lowered both lids, and who
squints or smiles has narrowed them from both sides, but neither has closed their eyes. The last two
are the middle of what does equally well on points of 34 people of MCD-rPPG whose lids were moved by
hand: from 0.34 to 0.45, and from 0.41 to 0.52."""
STOOD = 30
"""So many sightings of the open eye say where the upper lid stood before."""
OPEN = 80
"""In each few seconds the eye is open as far as this percentile says, however often it blinks."""
REMEMBERED, ENOUGH, USUAL = 60, 4, 75
"""Of the last so many words, five minutes, those count in which the head was held alike. At this
percentile of them is the own open eye, once there are so few. From 60 to 85 it is all the same, unless
the lids are down for most of five minutes. Then the lower ones take the closed eye for the open one."""
LEAST = 0.75
"""If the own open eye is known from before, that of now is not taken for less than so much of it.
Otherwise somebody whose eyes have been closed for minutes would seem to have them open."""

BLINK = 0.5
"""Seconds. A lid that is closed for longer has not blinked."""
HOLE = 0.4
"""Seconds. Over a longer hole nobody knows what the lids did."""
HALF = 0.5
"""So much of the time the lids have to be seen, or nothing is said of these seconds."""


def way(points: Array) -> tuple[float, float]:
    """Which way a face is turned: to the side, and down.

    It is where the tip of the nose lies from the middle between the eyes. Straight into the
    camera is about 0 and 0.6. How that goes with angles depends on the nose, and where a screen
    is depends on the desk. So nobody turns these into degrees: they are only held against those
    of the same person at the same desk.
    """

    side, down, _, _ = _measures(points)
    return side, down


def gap(points: Array) -> float:
    """How far the lids are apart, the mean of both eyes, in distances between the eyes as they
    would be if the face looked straight on."""

    return _measures(points)[2]


def _measures(points: Array) -> tuple[float, float, float, float]:
    """To the side, down, the gap between the lids, and how far the upper lid is above the corners."""

    left, right = points[LEFT_EYE].mean(0), points[RIGHT_EYE].mean(0)
    between = right - left
    apart = max(float(np.hypot(*between)), 1e-6)
    x, y = between / apart
    nose = points[NOSE_TIP] - (left + right) / 2
    side = float(nose[0] * x + nose[1] * y) / apart
    down = float(nose[1] * x - nose[0] * y) / apart
    upper = points[UPPER].mean(0)
    lids, above = points[LOWER].mean(0) - upper, points[CORNERS].mean(0) - upper
    longer = apart * (1 + (side / NOSE) ** 2) ** 0.5
    wide = float(lids[1] * x - lids[0] * y) / longer
    return side, down, wide, float(above[1] * x - above[0] * y) / longer


class Face:
    """Keeps what the points have said since somebody asked last. ``show`` gets them as they are.

    ``open`` is how far this person's eyes are open before this camera, if that is known from
    before. Without it nothing is said of the lids for the first twenty seconds.
    """

    def __init__(self, show: Callable[[Outline], None], open: float | None = None) -> None:
        self._show = show
        self._before = open
        self._seen: list[tuple[float, float, float, float, float, float]] = []
        """When, to the side, down, the gap between the lids, how far the upper one is above the
        corners, pixels between the eyes."""
        self._last: float | None = None
        """When it was seen last, before those."""
        self._words: deque[tuple[float, float]] = deque(maxlen=REMEMBERED)
        """Of each word, how far the eyes were open and how far down the face was turned."""
        self._stood: deque[float] = deque(maxlen=STOOD)
        """Where the upper lid was when the eye was open last."""
        self._now = _Closure()
        """The one that was not over at the end of the last word."""

    def add(self, at: float, points: Array) -> None:
        side, down, wide, above = _measures(points)
        apart = np.hypot(*(points[RIGHT_EYE].mean(0) - points[LEFT_EYE].mean(0)))
        self._seen.append((at, side, down, wide, above, float(apart)))
        self._show(tuple((x, y) for x, y in np.rint(points).astype(int).tolist()))

    @property
    def open(self) -> float | None:
        """This person's own open eye, the head held as usual, to be remembered for the next time."""

        if not self._words:
            return self._before
        return self._open_at(float(np.median([down for _, down in self._words])))

    def take(self) -> tuple[tuple[float, float] | None, Lids | None]:
        """The usual way of these moments and what the lids did, and begin anew."""

        seen, self._seen = np.array(self._seen), []
        if not len(seen):
            self._last, self._now = None, _Closure()
            return None, None
        side, down = np.median(seen[:, 1:3], 0)
        return (float(side), float(down)), self._lids(seen)

    def _open_at(self, down: float) -> float | None:
        """The own open eye with the face turned so far down."""

        alike = [wide for wide, at in self._words if abs(at - down) <= ALIKE]
        if len(alike) >= ENOUGH:
            now = float(np.percentile(alike, USUAL))
            return now if self._before is None else max(now, LEAST * self._before)
        # What is known from before belongs to the first way in which the head is held.
        return self._before if len(alike) == len(self._words) else None

    def _lids(self, seen: Array) -> Lids | None:
        at, side, down, wide, above, apart = seen.T
        steps = np.diff(at, prepend=at[0] if self._last is None else self._last)
        self._last = float(at[-1])
        steps = np.where(steps <= HOLE, steps, 0.0)
        good = (np.abs(side) <= ASIDE) & (apart >= SMALL)
        if good.any():
            held = float(np.median(down[good]))
            good &= np.abs(down - held) <= ALIKE
        told = float(steps[good].sum())
        if not good.any() or told < HALF * (at[-1] - at[0]):
            self._now = _Closure()
            return None
        self._words.append((float(np.percentile(wide[good], OPEN)), held))
        if (usual := self._open_at(held)) is None:
            self._now = _Closure()
            return None
        shut = good & (wide < CLOSED * usual)
        return Lids(told, self._closed(shut, good, steps, wide / usual, above / usual))

    def _closed(self, shut: Array, good: Array, steps: Array, wide: Array, above: Array) -> float:
        """For how many of these seconds the lids were closed, and not only lowered."""

        closed, now = 0.0, self._now
        now.here = 0.0
        for is_shut, is_good, step, gap_, lid in zip(shut, good, steps, wide, above, strict=True):
            if is_shut:
                if not now.seconds:
                    now.stood = float(np.median(self._stood)) if self._stood else None
                now.add(float(step), float(gap_), float(lid))
                continue
            if now.seconds:
                closed += now.here if now.counts else 0.0
                now = _Closure()
            if is_good and gap_ > (1 + CLOSED) / 2:
                self._stood.append(float(lid))
        self._now = now
        return closed + (now.here if now.seconds and now.counts else 0.0)


@dataclass(slots=True)
class _Closure:
    here: float = 0.0
    """Seconds of it since somebody asked last,"""
    seconds: float = 0.0
    """and all of them."""
    gaps: float = 0.0
    lids: float = 0.0
    """How far the lids were apart, and the upper one above the corners, added up over these."""
    stood: float | None = None
    """How far the upper one was above them before."""

    def add(self, step: float, gap_: float, lid: float) -> None:
        self.here += step
        self.seconds += step
        self.gaps += step * gap_
        self.lids += step * lid

    @property
    def counts(self) -> bool:
        """It is a blink, or the eye was really closed."""

        if self.seconds <= BLINK:
            return True
        fallen = FALLEN if self.stood is None else self.stood - self.lids / self.seconds
        return self.gaps < DEEP * self.seconds and fallen >= FALLEN
