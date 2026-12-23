"""What is left of the frames of one use, a batch at a time.

Each batch is worked on and let go. What is kept of it are the colours of 58 patches of skin
and of twelve beside the head for every frame, the points of the face a few times a second,
and how far the chest has gone up. When the camera closes, a look becomes two numbers, and
this goes too.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from cortex.services.camera import skin
from cortex.services.camera.answers import Nothing, Reading
from cortex.services.camera.boxes import Box, FindsFaces, next_box
from cortex.services.camera.chest import Chest, Coarse
from cortex.services.camera.frames import BLOCK, SIDE, Cut, Window, coarse
from cortex.services.camera.reading import DARK, Trace, read
from cortex.services.camera.waves import Array

GAP = 1.0
"""Seconds. Over a shorter hole the values are joined by straight lines. After a longer one,
or when the camera's clock was set, everything begins anew."""
POINTS_EVERY = 1 / 6
"""Seconds between two looks for the points of the face. They take three quarters of all the
energy. At this pace a nodding head is seen up to 160 times a minute."""
FACE_EVERY = 0.25
"""Seconds between two looks for a face, while there is none."""
PATIENCE = 0.5
"""Seconds for which the points may be missing: a hand, a quick turn. Then the face is gone."""
SMALLEST = 60.0
"""Pixels. Who is so far away does not sit at this Mac. It may be a picture on the wall."""
SAME = 0.6
"""If a second face is so much as large as the first, nobody can say whose pulse it is."""
STRAY = 24.0
"""Pixels that the face may move from the middle of the cut-out until that follows."""
BELOW, ASIDE, ROWS = 0.33, 1.4, 4
"""The chest begins below the chin by so much of the face's height, reaches from the middle
to each side by so many of its widths, and needs so many rows of blocks."""


class WatchesTheChest(Protocol):
    def add(self, at: float, picture: Coarse | None) -> object: ...


@dataclass(slots=True)
class _Stretch:
    """What is known of the frames since the last break."""

    times: list[float] = field(default_factory=list)
    cells: list[Array] = field(default_factory=list)
    seen: list[float] = field(default_factory=list)
    points: list[Array] = field(default_factory=list)
    light: list[float] = field(default_factory=list)
    chests: list[Chest] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return self.times[-1] - self.times[0] if self.times else 0.0

    def trace(self, last: float = float("inf")) -> Trace | None:
        """What a reading needs of it, or of its last seconds. ``None``: there is too little."""

        times, seen = np.array(self.times), np.array(self.seen)
        if len(times) < 2:
            return None
        n = int(np.searchsorted(times, times[-1] - last))
        m = int(np.searchsorted(seen, times[n]))
        if len(seen) - m < 2:
            return None
        chest = max(self.chests, key=lambda chest: len(chest.rises), default=None)
        colours = np.array(self.cells[n:])
        return Trace(
            times=times[n:],
            cells=colours[:, : skin.PATCHES],
            beside=colours[:, skin.PATCHES :],
            seen=seen[m:],
            points=np.array(self.points[m:]),
            rises=None if chest is None else np.array(chest.rises),
            light=float(np.median(self.light[m:])),
        )


class Traces:
    """Follows one face through the batches of one use.

    ``keep`` says for how many seconds the colours are kept, if not for all of them.
    ``watcher`` is told of every frame, with the picture of the chest if there is one.
    """

    def __init__(
        self,
        faces: FindsFaces,
        keep: float = float("inf"),
        watcher: WatchesTheChest | None = None,
    ) -> None:
        self._faces = faces
        self._keep = keep
        self._watcher = watcher
        self._now = _Stretch()
        self._longest = _Stretch()
        self._box: Box | None = None
        self._window: Window | None = None
        self._size = (0, 0)
        self._waiting: list[Cut] = []
        self._last: float | None = None
        self._next = -np.inf
        self._missed = 0.0
        """Seconds for which the points of the face have been missing."""
        self._light = 255.0
        self.frames = 0
        self.with_a_face = 0
        self.crowded = False
        """There were two faces of about the same size."""

    def add(self, cuts: Sequence[Cut]) -> Window | None:
        """Work on a batch, and say how the next frames are to be cut."""

        for each in cuts:
            if not self._in_order(each.at):
                continue
            self.frames += 1
            if self._box is None:
                self._look_for_a_face(each)
            picture = self._follow(each) if self._box is not None else None
            if self._watcher is not None:
                self._watcher.add(each.at, picture)
        self._read_colours()
        self._forget()
        self._aim()
        return self._window

    @property
    def seconds(self) -> float:
        """How long the present stretch is."""

        return self._now.seconds

    def trace(self) -> Trace | None:
        """The longest stretch without a break."""

        return max(self._now, self._longest, key=lambda stretch: stretch.seconds).trace()

    def recent(self, seconds: float) -> Trace | None:
        """At most the last so many seconds of the present stretch."""

        return self._now.trace(seconds)

    def reading(self) -> Reading:
        if self.crowded:
            return Reading(Nothing("not sure"), Nothing("not sure"))
        trace = self.trace()
        if trace is None or self.with_a_face < self.frames / 2:
            why = Nothing("too dark" if self._light < DARK else "no face")
            return Reading(why, why)
        return read(trace)

    # -- one frame ---------------------------------------------------------

    def _in_order(self, at: float) -> bool:
        """Whether it comes after the others. A frame that was overtaken is left out."""

        last = self._last
        if last is not None and 0 <= last - at <= GAP:
            return False
        if last is not None and abs(at - last) > GAP:
            self._break()
        self._last = at
        return True

    def _look_for_a_face(self, each: Cut) -> None:
        """In the whole frame, or after a break in the cut-outs that are still there."""

        if each.at < self._next:
            return
        self._next = each.at + FACE_EVERY
        self._light = float(each.luma[::16, ::16].mean())
        found = self._faces.find(each.luma, each.chroma)
        faces = [box for box in found if box.width >= SMALLEST]
        if not faces:
            return
        if each.window is None:
            self._size = each.luma.shape
            self.crowded = len(faces) > 1 and faces[1].width > SAME * faces[0].width
        self._box, self._next = faces[0].moved(*each.corner), each.at

    def _follow(self, each: Cut) -> Coarse | None:
        """Look where the face is now, and return the picture of the chest."""

        assert self._box is not None
        if each.at >= self._next - 1e-3:
            if self._see_points(each):
                self._missed = 0.0
            elif self._window is None or self._missed > PATIENCE:
                self._break()
                return None
            else:
                self._missed += POINTS_EVERY
                self._next = each.at + POINTS_EVERY
        self.with_a_face += 1
        self._waiting.append(each)
        chest = None if self._window is None else self._window.chest
        if chest is None:
            return None
        if each.window is None:
            picture = coarse(each.luma, *chest)
        elif each.window.chest == chest and each.chest is not None:
            picture = each.chest
        else:
            return None
        self._now.chests[-1].add(each.at, picture)
        return picture

    def _see_points(self, each: Cut) -> bool:
        assert self._box is not None
        x, y = each.corner
        points = self._faces.points(each.luma, each.chroma, self._box.moved(-x, -y))
        if points is None or np.ptp(points[:, 0]) < SMALLEST / 2:
            return False
        points = points + np.array([x, y], float)
        self._box = next_box(points)
        # Counted from the plan and not from this frame, so that no pace of the camera makes
        # them rarer than they should be.
        late = each.at - self._next
        self._next = each.at + POINTS_EVERY - (late if 0 < late < POINTS_EVERY else 0.0)
        self._now.seen.append(each.at)
        self._now.points.append(points)
        self._now.light.append(float(each.luma[::16, ::16].mean()))
        if self._window is None:
            self._window = self._around(points)
        return True

    # -- after a batch -----------------------------------------------------

    def _read_colours(self) -> None:
        """Of the frames for which the points of the next half second are known."""

        now = self._now
        if not now.seen:
            return
        ready = [each for each in self._waiting if each.at <= now.seen[-1] - skin.AHEAD]
        if not ready:
            return
        self._waiting = self._waiting[len(ready) :]
        times, seen = np.array([each.at for each in ready]), np.array(now.seen)
        # A little more than is looked at, or rounding would decide about the oldest.
        first = int(np.searchsorted(seen, times[0] - skin.BEHIND - POINTS_EVERY))
        places = skin.steady(times, seen[first:], np.array(now.points[first:]))
        planes = [(each.luma, each.chroma) for each in ready]
        now.cells.extend(skin.colours(planes, places, [each.corner for each in ready]))
        now.times.extend(times.tolist())

    def _forget(self) -> None:
        """What is older than anybody will ask for."""

        now = self._now
        if now.seconds <= self._keep + 5:
            return
        old = int(np.searchsorted(now.times, now.times[-1] - self._keep))
        del now.times[:old], now.cells[:old]
        old = int(np.searchsorted(now.seen, now.times[0] - skin.BEHIND - POINTS_EVERY))
        del now.seen[:old], now.points[:old], now.light[:old]

    def _aim(self) -> None:
        """Move the window if the face has strayed from the middle of it."""

        if self._box is None or self._window is None or not self._now.points:
            return
        x, y = self._box.middle
        left, top = self._window.corner
        if max(abs(x - left - SIDE / 2), abs(y - top - SIDE / 2)) > STRAY:
            self._window = self._around(self._now.points[-1])

    def _around(self, points: Array) -> Window:
        """The cut-out around these points, and what is below the chin."""

        high, wide = self._size
        low, up = points.max(0), points.min(0)
        x, y = (low + up) / 2
        chin, tall, broad = low[1], low[1] - up[1], low[0] - up[0]
        chest = None if self._window is None else self._window.chest
        # As long as the chin does not come down into it, the chest is looked at where it was.
        if chest is None or chin >= chest[1]:
            top = int(np.ceil((chin + BELOW * tall) / BLOCK)) * BLOCK
            left = int(max(0.0, x - ASIDE * broad)) // BLOCK * BLOCK
            across = int(min(float(wide), x + ASIDE * broad) - left) // BLOCK
            down = (high - top) // BLOCK
            chest = (left, top, across, down) if down >= ROWS else None
            if chest is not None:
                self._now.chests.append(Chest())
        return Window((_place(x, wide), _place(y, high)), chest)

    def _break(self) -> None:
        """Begin anew. The longest stretch until now is kept for the reading."""

        self._read_colours()
        self._longest = max(self._now, self._longest, key=lambda stretch: stretch.seconds)
        self._now, self._waiting = _Stretch(), []
        self._box = self._window = None
        self._next, self._missed = -np.inf, 0.0


def _place(middle: float, end: int) -> int:
    """Where a cut-out begins, as near as can be to having this in its middle."""

    return int(np.clip(middle - SIDE / 2, 0, max(0, end - SIDE))) // BLOCK * BLOCK
