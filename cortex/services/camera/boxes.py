"""Where a face is in a frame, and who finds it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cortex.services.camera.skin import Plane
from cortex.services.camera.waves import Array


@dataclass(frozen=True, slots=True)
class Box:
    """Of a face, in pixels from the top left."""

    x: float
    y: float
    width: float
    height: float

    @property
    def middle(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2

    def moved(self, x: float, y: float) -> Box:
        return Box(self.x + x, self.y + y, self.width, self.height)


class FindsFaces(Protocol):
    """Vision, or whatever stands in for it. ``faces.py`` says what its answers mean."""

    def find(self, luma: Plane, chroma: Plane) -> list[Box]:
        """Every face in the frame, the largest first."""

    def points(self, luma: Plane, chroma: Plane, box: Box) -> Array | None:
        """The 76 points of the face in this box, or ``None`` if there is no face in it."""


def next_box(points: Array) -> Box:
    """Where to look for the points the next time: a square around these."""

    low, high = points.min(0), points.max(0)
    side = 1.12 * max(high[0] - low[0], 0.75 * (high[1] - low[1]))
    x, y = (low + high) / 2 - side / 2
    return Box(float(x), float(y), float(side), float(side))
