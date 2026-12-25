"""When the person was at this Mac, as strokes on a line.

A stroke begins with the first touch and ends with the last one before a break
of five minutes, a locked screen, a closed lid or a pause. It is shared when it
ends, and every quarter of an hour in between, so that the other Macs can draw
the day without hearing about every minute of it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

BREAK_MS = 5 * 60_000
TELL_EVERY_MS = 15 * 60_000
THE_SAME_MS = 500
"""Two looks at one touch find it some milliseconds apart: the time and how long ago it was are read
one after the other. So a touch that seems to be this little before the first is that one."""


@dataclass(slots=True)
class Strokes:
    """The stroke being drawn on this Mac, if any. Times are wall-clock times."""

    start: int | None = None
    end: int = 0
    _told: int = 0

    def touched(self, wall_ms: int, idle_ms: int) -> list[tuple[int, int]]:
        """The person used the Mac ``idle_ms`` ago. Returns strokes to share."""

        at = wall_ms - max(0, idle_ms)
        told: list[tuple[int, int]] = []
        if self.start is not None and (at - self.end >= BREAK_MS or at < self.start - THE_SAME_MS):
            # They have had a break, or somebody has set the clock back.
            told += self.stop()
        if self.start is None:
            if wall_ms - at >= BREAK_MS:
                return told
            self.start = self.end = self._told = at
            return told
        self.end = max(self.end, at)
        if self.end - self._told >= TELL_EVERY_MS:
            self._told = self.end
            told.append((self.start, self.end))
        return told

    def stop(self) -> list[tuple[int, int]]:
        """Something ended the stay. Returns the stroke, unless it was a mere touch."""

        start, self.start = self.start, None
        return [(start, self.end)] if start is not None and self.end > start else []

    def current(self) -> tuple[int, int] | None:
        """The stroke as it stands, for drawing."""

        return None if self.start is None else (self.start, self.end)


def joined(stretches: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """In order, with those that touch as one."""

    found: list[tuple[int, int]] = []
    for first, until in sorted(stretches):
        if found and first <= found[-1][1]:
            found[-1] = found[-1][0], max(found[-1][1], until)
        else:
            found.append((first, until))
    return found
