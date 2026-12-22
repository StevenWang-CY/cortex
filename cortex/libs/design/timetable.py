"""Where the lines of a day go.

The desktop draws the timetable with Qt, the browser and the editor with SVG.
This is the one calculation behind all of them; ``geometry.ts`` in
``cortex/apps/shared/src/ui`` is its twin, and ``contracts/timetable.json``
holds both to the same points.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from cortex.libs.schemas.views import Timetable

JOIN_MS = 45 * 60_000
"""Turning up at another Mac within this time is one movement: a slanted line,
as a train between two stations. Later than that, it was a break."""

LEAN = 0.6
"""How far a change of Macs leans at the least, as a share of its height. A
quicker change would be a wall, and two of them in a row a scribble."""

SHORTEST = 2.0
"""A stay of a few minutes still has to be seen."""

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Frame:
    """The space there is, in pixels. ``top`` is the height of the first Mac's line."""

    width: float
    top: float
    gap: float
    left: float = 0
    right: float = 0


@dataclass(frozen=True, slots=True)
class Drawing:
    ticks: list[tuple[float, str]] = field(default_factory=list)
    lanes: list[float] = field(default_factory=list)
    lines: list[list[Point]] = field(default_factory=list)
    marks: list[Point] = field(default_factory=list)
    now: float | None = None


def lay_out(table: Timetable, frame: Frame) -> Drawing:
    span = max(1, table.end - table.start)
    room = frame.width - frame.left - frame.right

    def across(at: int) -> float:
        return frame.left + (at - table.start) / span * room

    def down(lane: int) -> float:
        return frame.top + lane * frame.gap

    lines: list[list[Point]] = []
    lane, begun, ended, ended_at = -1, 0.0, 0.0, 0
    for stroke in table.strokes:
        start = across(stroke.start)
        end = max(across(stroke.end), start + SHORTEST)
        moved = lines and stroke.lane != lane and stroke.start - ended_at <= JOIN_MS
        if moved:
            short = LEAN * frame.gap * abs(stroke.lane - lane) - (start - ended)
            if short > 0:
                ended -= min(short / 2, (ended - begun) / 2)
                start += min(short / 2, (end - start) / 2)
                lines[-1][-1] = (_even(ended), _even(down(lane)))
        else:
            lines.append([])
        lane, begun, ended, ended_at = stroke.lane, start, end, stroke.end
        lines[-1] += [(_even(start), _even(down(lane))), (_even(end), _even(down(lane)))]
    return Drawing(
        ticks=[(_even(across(tick.at)), tick.label) for tick in table.ticks],
        lanes=[_even(down(index)) for index in range(len(table.lanes))],
        lines=lines,
        marks=[(_even(across(mark.at)), _even(down(mark.lane))) for mark in table.marks],
        now=None if table.now is None else _even(across(table.now)),
    )


def _even(value: float) -> float:
    """Hundredths of a pixel, rounded the way JavaScript does."""

    return math.floor(value * 100 + 0.5) / 100
