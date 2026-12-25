"""Which way somebody looks when they look at a screen.

Nobody says where the screens stand, and the camera may stand anywhere. But whoever has a hand on the
pointer or the keys has their face turned to what they do there. So the ways it was turned in such
moments are remembered, those of the last hour, and a way is elsewhere if hardly any of them was near
it. This needs no angles and no setting up, finds two displays as well as one, and comes along to
another desk.

It knows by itself how wrong it is. Each moment with a hand at work is asked about before it is
learned, and the answer should be "at the screen". If it is not once in five times, they sit another
way than before, and nothing is said until that is learned anew.
"""

from __future__ import annotations

from collections import Counter, deque

Way = tuple[float, float]

KEPT = 720
"""Moments of five seconds with a hand at work, which makes an hour."""
ENOUGH = 240
"""Before so many nobody says anything. That is twenty minutes. Sooner, a display that they have not
touched yet would be taken for elsewhere too often."""
FEW = 0.03
"""If less than so much of these moments was near a way, there is no screen. A display that is in use
has more. Whoever looks at their phone with a hand on the mouse seldom gets that far."""
CELL, NEAR = 0.05, 3
"""The width of a cell in which ways are counted, in distances between the eyes. Turning the head by
five degrees is about as much. Near is what is no more than so many cells away."""
ASKED, WRONG = 40, 8
"""If so many of the last ones were taken for elsewhere although a hand was at work, it begins anew
with these."""

_NEAR = tuple(
    (dx, dy)
    for dx in range(-NEAR, NEAR + 1) for dy in range(-NEAR, NEAR + 1)
    if dx * dx + dy * dy <= NEAR * NEAR
)  # fmt: skip


class Screens:
    def __init__(self) -> None:
        self._ways: deque[tuple[int, int]] = deque(maxlen=KEPT)
        self._cells: Counter[tuple[int, int]] = Counter()
        self._asked: deque[bool] = deque(maxlen=ASKED)
        """Whether each of the last ones would have been taken for elsewhere."""

    @property
    def known(self) -> bool:
        return len(self._ways) >= ENOUGH

    def at_work(self, way: Way) -> None:
        """Their face was turned this way, and a hand was at the pointer or the keys."""

        if self.known:
            self._asked.append(bool(self.is_elsewhere(way)))
            if sum(self._asked) > WRONG:
                self._begin_with(list(self._ways)[1 - ASKED :])
        if len(self._ways) == KEPT:
            self._cells[self._ways[0]] -= 1
        cell = _cell(way)
        self._ways.append(cell)
        self._cells[cell] += 1

    def is_elsewhere(self, way: Way) -> bool | None:
        """They do not look at any of the screens. ``None`` as long as nobody can tell."""

        if not self.known:
            return None
        x, y = _cell(way)
        near = sum(self._cells[x + dx, y + dy] for dx, dy in _NEAR)
        return near < FEW * len(self._ways)

    def forget(self) -> None:
        self._begin_with([])

    def _begin_with(self, ways: list[tuple[int, int]]) -> None:
        self._ways = deque(ways, maxlen=KEPT)
        self._cells = Counter(ways)
        self._asked.clear()


def _cell(way: Way) -> tuple[int, int]:
    return round(way[0] / CELL), round(way[1] / CELL)


__all__ = ["ENOUGH", "KEPT", "Screens", "Way"]
