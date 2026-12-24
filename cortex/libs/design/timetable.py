"""Where the lines of a day go.

The desktop draws the timetable with Qt, the browser and the editor with SVG.
This is the one calculation behind all of them; ``geometry.ts`` in
``cortex/apps/shared/src/ui`` is its twin, and ``contracts/timetable.json``
holds both to the same points.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from cortex.libs.schemas.views import Stroke, Timetable, Underline

JOIN_MS = 45 * 60_000
"""Turning up at another Mac within this time is one movement: a slanted line,
as a train between two stations. Later than that, it was a break."""

LEAN = 0.6
"""How far a change of Macs leans at the least, as a share of its height. A
quicker change would be a wall, and two of them in a row a scribble."""

SHORTEST = 2.0
"""A stay of a few minutes still has to be seen."""

SWELL = 1.5
"""Where the focus was deepest, the line is wider by so many of its widths."""

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Frame:
    """The space there is, in pixels. ``top`` is the height of the first Mac's line."""

    width: float
    top: float
    gap: float
    left: float = 0
    right: float = 0
    stroke: float = 0
    """How wide the person's line is where nothing is said about it."""
    under: float = 0
    """How far below the middle of it a stretch is underlined. 0 where there is no room."""


@dataclass(frozen=True, slots=True)
class Drawing:
    ticks: list[tuple[float, str]] = field(default_factory=list)
    lanes: list[float] = field(default_factory=list)
    lines: list[list[Point]] = field(default_factory=list)
    """Where the person went: through the middle of their line."""
    bodies: list[list[Point]] = field(default_factory=list)
    """The same lines with their width: once around each, to be filled."""
    underlined: list[tuple[float, float, float, str]] = field(default_factory=list)
    """From where to where, how far down, and why."""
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
    drawn: list[list[Stroke]] = []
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
            drawn.append([])
        drawn[-1].append(stroke)
        lane, begun, ended, ended_at = stroke.lane, start, end, stroke.end
        lines[-1] += [(_even(start), _even(down(lane))), (_even(end), _even(down(lane)))]
    return Drawing(
        ticks=[(_even(across(tick.at)), tick.label) for tick in table.ticks],
        lanes=[_even(down(index)) for index in range(len(table.lanes))],
        lines=lines,
        bodies=[
            _body(line, strokes, frame.stroke) for line, strokes in zip(lines, drawn, strict=True)
        ],
        underlined=[
            (_even(begin), _even(end), _even(down(part.lane) + frame.under), part.text)
            for part in (table.underlined if frame.under else ())
            for begin, end in _where(part, lines, drawn, across)
        ],
        marks=[(_even(across(mark.at)), _even(down(mark.lane))) for mark in table.marks],
        now=None if table.now is None else _even(across(table.now)),
    )


def _body(line: Sequence[Point], strokes: Sequence[Stroke], width: float) -> list[Point]:
    """Once around a line. Every stay is level, from one point of the line to the next, and
    between two stays the line leans over to the other Mac. There it says nothing about how
    somebody stayed, so it has its usual width.
    """

    above: list[Point] = []
    below: list[Point] = []
    for index, stroke in enumerate(strokes):
        (start, y), (end, _) = line[2 * index], line[2 * index + 1]
        weights = stroke.weight if len(stroke.weight) > 1 else (0, 0)
        last = len(weights) - 1
        step = (end - start) / last
        for place, weight in enumerate(weights):
            leans = None
            if place == 0 and index:
                leans = line[2 * index - 1], line[2 * index]
            elif place == last and index + 1 < len(strokes):
                leans = line[2 * index + 1], line[2 * index + 2]
            x = start + (end - start) * place / last
            half = width * (1 + SWELL * (0 if leans else weight) / 100) / 2
            # On a stay of a few minutes the cut goes no farther than its middle.
            cut = max(-step / 2, min(_slant(*leans) * half, step / 2)) if leans else 0.0
            above.append((_even(x - cut), _even(y - half)))
            below.append((_even(x + cut), _even(y + half)))
    return above + below[::-1]


def _slant(one: Point, other: Point) -> float:
    """How a corner is cut where a level part meets the one that leans from ``one`` point
    to the ``other``, so that both keep their width."""

    along, down = other[0] - one[0], other[1] - one[1]
    if along <= 0:
        return 0.0
    return -down / (math.sqrt(along * along + down * down) + along)


def _where(
    part: Underline,
    lines: Sequence[Sequence[Point]],
    drawn: Sequence[Sequence[Stroke]],
    across: Callable[[int], float],
) -> list[tuple[float, float]]:
    """From where to where a stretch is seen: no farther than the line is level there."""

    begins, ends = [], []
    for line, strokes in zip(lines, drawn, strict=True):
        for index, stroke in enumerate(strokes):
            if stroke.lane == part.lane and stroke.start < part.end and part.start < stroke.end:
                begins.append(max(across(part.start), line[2 * index][0]))
                ends.append(min(across(part.end), line[2 * index + 1][0]))
    return [(min(begins), max(max(ends), min(begins) + SHORTEST))] if begins else []


def _even(value: float) -> float:
    """Hundredths of a pixel, rounded the way JavaScript does."""

    return math.floor(value * 100 + 0.5) / 100
