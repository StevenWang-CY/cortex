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

STEEP = 0.25
"""Beside a change of Macs the line grows wider by no more than this for each pixel. On a stay of a
few minutes its weight would be a thorn."""

NAMES = 0.24
"""At most this share of the width is for the names of the Macs. They stand before the lines, as
the stations of a printed timetable do."""

LONGEST = 160
"""However wide a page is, a name has no more pixels than this."""

BEFORE = 12
"""Between the longest name and the lines."""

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
    names: Sequence[float] = ()
    """How long the name of each Mac is, where they are written. One Mac alone needs none."""


@dataclass(frozen=True, slots=True)
class Drawing:
    begin: float = 0
    """Where the lines of the Macs begin: at the edge of the page, or after their names. They run
    out of the page at the other side."""
    room: int = 0
    """So long can a name be. The rest of a longer one is cut."""
    hours: tuple[float, float] = (0, 0)
    """Where the first moment of the table is, and where the last."""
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
    agreed: tuple[float, str] | None = None
    """Where that is over which was agreed on, and its time."""


def lay_out(table: Timetable, frame: Frame) -> Drawing:
    named = len(table.lanes) > 1 and max(frame.names, default=0) > 0
    room = math.ceil(min(max(frame.names), NAMES * frame.width, LONGEST)) if named else 0
    begin = frame.left + room + BEFORE if named else 0
    left, right = begin if named else frame.left, frame.width - frame.right
    span = max(1, table.end - table.start)

    def across(at: int) -> float:
        return left + (at - table.start) / span * (right - left)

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
        begin=begin,
        room=room,
        hours=(left, right),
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
        agreed=(
            None if table.agreed is None else (_even(across(table.agreed.at)), table.agreed.label)
        ),
    )


def _body(line: Sequence[Point], strokes: Sequence[Stroke], width: float) -> list[Point]:
    """Once around a line. Every stay is level, from one point of the line to the next, and
    between two stays the line leans over to the other Mac. There it says nothing about how
    somebody stayed, so it has its usual width.
    """

    above: list[Point] = []
    below: list[Point] = []
    half = width / 2
    for index, stroke in enumerate(strokes):
        begin, end = line[2 * index], line[2 * index + 1]
        comes = _turn(line[2 * index - 1], begin, half, -1) if index else _END
        goes = _turn(end, line[2 * index + 2], half, 1) if index + 1 < len(strokes) else _END
        level = _swelling(begin, end, stroke.weight, comes, goes, half)
        for side, edge in ((-1, above), (1, below)):
            y = begin[1] + side * half
            one, other = begin[0] + side * comes.cut, end[0] + side * goes.cut
            if one > other:
                # A stay so short that on the inside there is nothing level: the two edges meet.
                points = [_meeting(one, other, y, comes, goes)]
            else:
                points = [(x, begin[1] + side * wide) for x, wide in level]
                points = [(one, y)] * bool(comes.cut) + points + [(other, y)] * bool(goes.cut)
            for x, down in points:
                # Between stays of a minute or two it is nearly a wall, and still never runs back.
                edge.append((max(_even(x), edge[-1][0]) if edge else _even(x), _even(down)))
    return above + below[::-1]


@dataclass(frozen=True, slots=True)
class _Turn:
    """Where a level part meets one that leans."""

    cut: float
    """How far the corner below the line is behind the middle of it, and the one above before it. So
    both parts keep their width."""
    slope: float
    """How far the leaning part goes across for each pixel down."""
    away: float
    """How far below this line that of the other Mac is, or above it, if that is negative."""


_END = _Turn(0, 0, 0)
"""Where the line begins or ends it is cut straight."""


def _turn(one: Point, other: Point, half: float, way: int) -> _Turn:
    """``way`` is 1 if the line leaves here for the ``other`` point, and -1 if it comes from ``one``."""

    along, down = other[0] - one[0], other[1] - one[1]
    if not down:
        return _END  # Whoever wants only the hours has no room between the Macs.
    cut = -down / (math.sqrt(along * along + down * down) + along) * half
    return _Turn(cut, along / down, way * down)


def _meeting(one: float, other: float, y: float, comes: _Turn, goes: _Turn) -> Point:
    """Where the edges of the way there and of the way back meet: over there, on the side of the
    other Mac. Two walls never do, and then it is at its line."""

    apart, over = abs(comes.slope - goes.slope), comes.away or goes.away
    far = min(abs(over), abs(goes.away or over))
    deep = math.copysign(min((one - other) / apart, far) if apart else far, over)
    return one + comes.slope * deep, y + deep


def _swelling(
    begin: Point, end: Point, weights: Sequence[int], comes: _Turn, goes: _Turn, half: float
) -> list[tuple[float, float]]:
    """How far the line reaches above and below its middle on the level part of a stay, but for the
    corners. The weight comes slowly beside them."""

    if len(weights) < 2:
        weights = (0, 0)
    found, last = [], len(weights) - 1
    for place, weight in enumerate(weights):
        x = begin[0] + (end[0] - begin[0]) * place / last
        near = min(
            x - begin[0] - abs(comes.cut) if comes.cut else math.inf,
            end[0] - x - abs(goes.cut) if goes.cut else math.inf,
        )
        if near > 0:
            found.append((x, min(half * (1 + SWELL * weight / 100), half + STEEP * near)))
    return found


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
