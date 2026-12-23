"""The last breath of the person, as a line beside the one to follow. No Qt."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from cortex.apps.desktop_shell.views.breathing.model import BREATH

AHEAD: Final = 1.0
"""Seconds. So far before the dot the last breath is wiped away, to make room for this one."""
_BROKEN: Final = 0.5
"""Seconds. A longer silence is a gap in the line."""
_FARTHEST: Final = 1.5
"""How far a very deep breath goes, where 1 is a usual one."""
OVER: Final = (_FARTHEST - 1) / 2
"""So much of the height of the line to follow is needed above it and below it."""


@dataclass(frozen=True, slots=True)
class Piece:
    """A short straight piece of the line. ``x`` goes from 0 to 1 with every breath, and
    ``y`` from 0 to 1 with the line to follow."""

    since: float
    x: float
    y: float
    to_x: float
    to_y: float


class Trail:
    """Each moment stands where the dot was then."""

    def __init__(self) -> None:
        self.pieces: deque[Piece] = deque()
        self._new: list[Piece] = []
        self._last: tuple[float, float | None] = (0.0, None)

    def hear(self, points: Iterable[tuple[float, float | None]]) -> None:
        """Take in the next moments: seconds since the first breath, and how high the chest was,
        from -1 to 1. ``None``: it could not be seen."""

        for at, height in points:
            before, was = self._last
            if at <= before:
                continue
            level = None if height is None else (1 + max(-_FARTHEST, min(_FARTHEST, height))) / 2
            self._last = at, level
            if level is not None and was is not None and at - before <= _BROKEN:
                self._new.extend(_between(before, was, at, level))

    def go_on(self, seconds: float) -> list[Piece]:
        """Show what has come since the last time, and wipe away what the dot comes near to.
        Says what is another now."""

        changed, self._new = self._new, []
        self.pieces.extend(changed)
        while self.pieces and self.pieces[0].since <= seconds - BREATH + AHEAD:
            changed.append(self.pieces.popleft())
        return changed


def _between(at: float, level: float, then: float, next_level: float) -> list[Piece]:
    """From one moment to the next. Over the end of a breath it goes out at the right edge and
    comes in at the left one."""

    breath, x = divmod(at, BREATH)
    next_breath, to_x = divmod(then, BREATH)
    if breath == next_breath:
        return [Piece(at, x / BREATH, level, to_x / BREATH, next_level)]
    share = (BREATH - x) / (then - at)
    edge = level + share * (next_level - level)
    return [Piece(at, x / BREATH, level, 1.0, edge), Piece(at, 0.0, edge, to_x / BREATH, next_level)]
