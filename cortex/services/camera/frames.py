"""Frames on their way from the camera to the work.

The camera's own thread cuts each frame down at once to what is needed of it, and the rest
is never copied. What is kept waits here until its batch is full. The room is limited, and
when it is full nobody wants another frame: then the work has fallen behind or stands still,
the use of the camera ends, and the light goes out.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import Condition

import numpy as np

from cortex.services.camera.chest import Coarse
from cortex.services.camera.skin import Plane

SIDE = 352
"""Pixels. The cut-out around the face, large enough for one that is 30 cm away."""
BLOCK = 8
"""Pixels that become one value of the coarse grey picture, in each direction."""

WHOLE_EVERY = 5.0
"""Seconds. So often one frame is kept whole, to see whether somebody else has come."""

ROOM = 4.0
"""Seconds of frames that may wait,"""
MOST = 160
"""and how many, whatever the camera's clock says."""
STEP = 1.0
"""Seconds. If two frames lie further apart, the camera's clock was set, or it has slept."""
NEARLY = 0.03
"""Seconds. The stamps of frames tremble. A batch that lacks so little is a whole one."""


@dataclass(frozen=True, slots=True)
class Frame:
    """One picture in the camera's own memory. It is gone when the call that brought it ends."""

    at: float
    """Seconds, when it was taken, on the camera's clock."""
    luma: Plane
    """Brightness, a value for each pixel."""
    chroma: Plane
    """Colour, half as high: one Cb and one Cr in turn for every four pixels."""


@dataclass(frozen=True, slots=True)
class Window:
    """Which part of the frames is kept."""

    corner: tuple[int, int]
    """The top left of the cut-out around the face: x, y."""
    chest: tuple[int, int, int, int] | None
    """What is below the chin: x, y, and how many blocks across and down. ``None``: the
    picture ends there."""


@dataclass(frozen=True, slots=True)
class Cut:
    """What is kept of a frame until its batch is worked on."""

    at: float
    luma: Plane
    chroma: Plane
    window: Window | None
    """``None``: this is the whole frame. Nobody knows yet where the face is, or it is time to
    look around."""
    chest: Coarse | None = None

    @property
    def corner(self) -> tuple[int, int]:
        return (0, 0) if self.window is None else self.window.corner


def cut(frame: Frame, window: Window | None) -> Cut:
    if window is None:
        return Cut(frame.at, frame.luma.copy(), frame.chroma.copy(), None)
    x, y = window.corner
    luma = frame.luma[y : y + SIDE, x : x + SIDE].copy()
    chroma = frame.chroma[y // 2 : (y + SIDE) // 2, x : x + SIDE].copy()
    chest = None if window.chest is None else coarse(frame.luma, *window.chest)
    return Cut(frame.at, luma, chroma, window, chest)


def coarse(luma: Plane, x: int, y: int, across: int, down: int) -> Coarse:
    """The mean grey of each block. Every second pixel in both directions is enough."""

    part = luma[y : y + down * BLOCK : 2, x : x + across * BLOCK : 2]
    half = BLOCK // 2
    rows = np.add.reduceat(part, np.arange(0, down * half, half), axis=0, dtype=np.float32)
    return np.asarray(rows.reshape(down, across, half).sum(2) / half**2, np.float32)


class Ring:
    """The frames that wait. The camera's thread puts them in, one other takes them out."""

    def __init__(self) -> None:
        self.window: Window | None = None
        """How the next frames are cut. Whoever takes them says so."""
        self.every = 0.0
        """Seconds that have to lie between two of them. The others are not needed."""
        self._last: float | None = None
        self._whole = -np.inf
        self._cuts: list[Cut] = []
        self._long = 0.0
        """How many seconds of frames have come since the last ones were taken out."""
        self._news = Condition()
        self._wanted = 0.0
        self._closed = False

    def put(self, frame: Frame) -> bool:
        """Keep what is needed of it. Say whether there is room for more, and need of it."""

        with self._news:
            step = 0.0 if self._last is None else frame.at - self._last
            if self._last is not None and 0 <= step < self.every:
                return not self._closed
            self._last = frame.at
            window = self.window
            if window is None or not 0 <= frame.at - self._whole < WHOLE_EVERY:
                window, self._whole = None, frame.at
        kept = cut(frame, window)
        with self._news:
            if self._closed:  # perhaps while it was cut
                return False
            self._cuts.append(kept)
            self._long += step if 0 < step <= STEP else 0.0
            # Whoever waits is woken for a whole batch and not for every frame.
            if self._full():
                self._news.notify()
            return self._long <= ROOM and len(self._cuts) < MOST

    def take(self, seconds: float, patience: float) -> list[Cut]:
        """Wait for so many seconds of frames, at most for as long as ``patience``.

        It returns what is there, which is nothing if none has come or the ring is closed.
        """

        with self._news:
            self._wanted = seconds
            self._news.wait_for(lambda: self._closed or self._full(), patience)
            cuts, self._cuts, self._long = self._cuts, [], 0.0
            return cuts

    def close(self) -> None:
        """No more frames, and nobody waits for any."""

        with self._news:
            self._closed = True
            self._cuts = []
            self._news.notify_all()

    def _full(self) -> bool:
        return bool(self._cuts) and self._long >= self._wanted - NEARLY
