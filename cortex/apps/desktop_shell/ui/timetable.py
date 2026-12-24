"""A day as lines. The twin of ``timetable.tsx`` in ``cortex/apps/shared/src/ui``.

``cortex.libs.design.timetable`` says where the points are; here is how they
are drawn, and where the words find room. The numbers and the rules below are the
same in both.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final, Literal

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QLabel, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.motion import FirstLook, Slide
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.layer import Layer
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, typeset
from cortex.libs.design.timetable import Drawing, Frame, lay_out
from cortex.libs.schemas.views import Part, Underline
from cortex.libs.schemas.views import Timetable as Table


@dataclass(frozen=True, slots=True)
class _Look:
    """All lengths in pixels."""

    gap: float
    stroke: float
    """How wide the person's line is where nothing is said about it."""
    under: float
    """How far below the middle of it a stretch is underlined."""
    band: float
    """The width of the marker."""
    ring: float
    head: float
    foot: float
    words: float
    """How far below a line its words stand."""
    hours: bool = True
    names: bool = True
    notes: bool = True


Size = Literal["page", "window", "small"]

LOOKS: Final[dict[Size, _Look]] = {
    "page": _Look(gap=76, stroke=5.4, under=8.2, band=13, ring=5, head=62.5, foot=35.5, words=23.5),
    "window": _Look(
        gap=46, stroke=3.6, under=6.3, band=8, ring=3.2, head=46.5, foot=27.5, words=18.5, notes=False
    ),
    # One of many beside each other: the lines alone.
    "small": _Look(
        gap=14, stroke=1.9, under=0, band=0, ring=0, head=6.5, foot=7.5, words=0,
        hours=False, names=False, notes=False,
    ),
}

_HOUR: Final = face("hour")
_LABEL: Final = face("label")
_CLEAR: Final = 4
"""Between words and whatever crosses the line they stand under."""
_EDGE: Final = 2
"""The same at the first and the last hour. Any nearer, and the paper around the words would cut them."""
_BAR: Final = 0.42
"""The width of each of the two bars of a held marker, as a share of the marker."""
_LEAST: Final = 48
"""A name that is cut shorter than this says nothing."""
_HOURS: Final = 24
"""How much of the top the labels of the hours take."""
_OVER: Final = 1.8
"""The highlighter over a stretch reaches so far beyond its underline."""


def height_of(size: Size, lanes: int) -> int:
    look = LOOKS[size]
    return math.ceil(look.head + look.gap * max(0, lanes - 1) + look.foot)


class Timetable(QLabel):
    """Drawn once and kept as a picture; at rest nothing is drawn again."""

    def __init__(
        self, table: Table, size: Size, *, margin: int = 0, held: bool = False
    ) -> None:
        """``margin`` is kept free at both ends of the hours. The Macs' lines run on to the edge."""

        super().__init__()
        self._look = LOOKS[size]
        self._size: Size = size
        self._margin = margin
        self._table = table
        self._held = held
        self._meant: Part | None = None
        self._layer = Layer(self, lambda painter: self._draw(painter, 1.0))
        self._drawn = Slide(self, lambda _: self.update(), at=1.0)
        self._waiting: tuple[FirstLook, str] | None = None
        # A label with a picture is announced as a picture, a plain widget not at all.
        self.setPixmap(QPixmap(1, 1))
        self.setAccessibleName(table.spoken)

    def set_table(self, table: Table, *, held: bool = False) -> bool:
        """Show another day, or the same one some minutes later. ``held``: Cortex is paused."""

        if held == self._held and table == self._table:
            return False
        taller = len(table.lanes) != len(self._table.lanes)
        self._table, self._held = table, held
        self._layer.forget()
        self.setAccessibleName(table.spoken)
        self._tell_the_rest()
        if taller:
            self.updateGeometry()
        self.update()
        return True

    def mean(self, part: Part | None) -> None:
        """Put the highlighter over a stretch of the line at this Mac: this one is meant. As long as
        it is there, there is none at now."""

        if part != self._meant:
            self._meant = part
            self._layer.forget()
            self.update()

    def draw_itself(self, first: FirstLook, day: str) -> None:
        """Let the line grow from left to right when somebody sees ``day`` for the first time.

        A view says this with every document. Most of them come while nobody looks: then it
        waits for the window to be opened.
        """

        self._waiting = first, day
        if self.isVisible():
            self._draw_if_first()

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._draw_if_first()

    def _draw_if_first(self) -> None:
        waiting, self._waiting = self._waiting, None
        if waiting is not None and waiting[0].at(waiting[1]):
            self._drawn.jump(0.0)
            self._drawn.draw(1.0)

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(112 if self._size == "small" else 400, height_of(self._size, len(self._table.lanes)))

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, self.sizeHint().height())

    def drawing(self) -> Drawing:
        """The points at the present width."""

        return lay_out(self._table, self._frame())

    def _frame(self) -> Frame:
        look = self._look
        return Frame(
            width=self.width(), top=look.head, gap=look.gap, left=self._margin, right=self._margin,
            stroke=look.stroke, under=look.under,
        )

    def places(self, parts: Sequence[Part]) -> list[tuple[Part, float, float, float]]:
        """From where to where each of these stretches of the line at this Mac is drawn, and how
        far down. They are laid out as an underline is, so that the two never miss each other."""

        here = next((index for index, lane in enumerate(self._table.lanes) if lane.here), None)
        if here is None or not parts:
            return []
        drawn = lay_out(self._table.model_copy(update={"underlined": tuple(
            Underline(lane=here, start=part.start, end=part.end, text=str(index))
            for index, part in enumerate(parts)
        )}), self._frame())
        return [
            (parts[int(index)], begin, end, drawn.lanes[here]) for begin, end, _, index in drawn.underlined
        ]

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            if self._drawn.moving:
                self._draw(painter, self._drawn.at)
            else:
                painter.drawPixmap(0, 0, self._layer.picture())

    def _draw(self, painter: QPainter, shown: float) -> None:
        look, palette, drawing = self._look, palette_of(self), self.drawing()
        height = height_of(self._size, len(drawing.lanes))
        top = _HOURS if look.hours else 0
        bottom = height - (8 if look.names else 0)
        meant = [
            QRectF(begin, y - look.under - _OVER, end - begin, 2 * (look.under + _OVER))
            for _, begin, end, y in self.places([self._meant] if self._meant is not None else [])
        ]
        now = drawing.now if look.band and (self._held or not meant) else None
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if look.band:
            for x, _ in drawing.ticks:
                painter.fillRect(QRectF(math.floor(x), top, 1, bottom - top), palette.rule)
        if look.hours:
            for x, label in drawing.ticks:
                block = typeset(label, _HOUR)
                block.draw(painter, x - block.width / 2, 0, palette.ink_3)
        if now is not None and not self._held:
            painter.fillRect(QRectF(now - look.band / 2, top, look.band, bottom - top), palette.mark)
        for box in meant:
            painter.fillRect(box, palette.mark)
        for y in drawing.lanes:
            line = palette.rule if self._size == "small" else palette.lane
            painter.fillRect(QRectF(0, math.floor(y), self.width(), 1), line)

        painter.save()
        if shown < 1:
            painter.setClipRect(QRectF(0, 0, self.width() * shown, height))
        self._draw_line(painter, drawing, palette.ink)
        for box in meant:
            painter.setClipRect(box)
            self._draw_line(painter, drawing, palette.on_mark)
        painter.restore()

        if now is not None and self._held:
            # As on a pause key. The day's line ends at the first bar.
            for x in (now - look.band * _BAR, now + look.band * _BAR):
                painter.fillRect(QRectF(x, top, look.band * _BAR, bottom - top), palette.ink)
        if look.ring:
            painter.setPen(QPen(palette.ink, look.ring * 0.42))
            painter.setBrush(ground_of(self))
            # A ring at the moment of a pause stands beside the bars. On the first, it is a keyhole.
            free = math.inf if now is None or not self._held else now - look.band * _BAR - 1.7 * look.ring
            for x, y in drawing.marks:
                painter.drawEllipse(QPointF(min(x, free), y - look.gap * 0.27), look.ring, look.ring)
        for part in self._words(drawing):
            ink = palette.ink_2 if part.here else palette.ink_3
            part.words.draw(painter, part.x, part.y, ink, halo=ground_of(self))

    def _draw_line(self, painter: QPainter, drawing: Drawing, ink: QColor) -> None:
        """Where the person was, and what was hard going."""

        painter.fillPath(shape_of(drawing), ink)
        for begin, end, y, _ in drawing.underlined:
            painter.fillRect(QRectF(begin, math.floor(y), end - begin, 1), ink)

    def _words(self, drawing: Drawing) -> list[_Words]:
        """What stands under the lines of the Macs, and where: first why something is
        underlined, then the names, which find another place more easily."""

        look = self._look
        left, right = float(self._margin + _EDGE), float(self.width() - self._margin - _EDGE)
        found: list[_Words] = []
        for lane, y in zip(self._table.lanes, drawing.lanes, strict=True):
            taken = _in_the_way(drawing, y, look)
            depth = y + look.words - _LABEL.baseline
            underlined = [part for part in drawing.underlined if y < part[2] < y + look.gap]
            for begin, end, _, why in underlined if look.notes else ():
                words = typeset(why, _LABEL)
                x = _beside(begin, end, words.width, _free(taken, left, right))
                if x is not None:
                    found.append(_Words(words, x, depth, why, here=True))
                    taken.append((x, x + words.width))
            if not look.names or len(drawing.lanes) < 2:
                continue
            # Under an underline a name looks like the reason for it. That is still better than half a name.
            apart = [*taken, *((begin, end) for begin, end, _, _ in underlined)]
            choices = _free(apart, left, right), _free(taken, left, right)
            words, x = _find_place(lane.label, choices, left, right)
            found.append(_Words(words, x, depth, lane.label, lane.here))
        return found

    def _tell_the_rest(self) -> None:
        cut = [part.whole for part in self._words(self.drawing()) if part.words.cut]
        show_whole(self, "; ".join(cut), cut=bool(cut))

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_the_rest()


@dataclass(frozen=True, slots=True)
class _Words:
    """The name of a Mac, or a fact about a stretch, set and at its place."""

    words: Block
    x: float
    y: float
    whole: str
    here: bool


_Span = tuple[float, float]


def _in_the_way(drawing: Drawing, lane: float, look: _Look) -> list[_Span]:
    """Where the way to another Mac, or the marker, passes the words below this line."""

    spans = []
    if drawing.now is not None:
        spans.append((drawing.now - look.band / 2, drawing.now + look.band / 2))
    for line in drawing.lines:
        for one, other in pairwise(line):
            if one[1] == other[1] or min(one[1], other[1]) != lane:
                continue
            # From this line down to the other Mac's, wherever the person came from.
            (above, _), (below, bottom) = sorted((one, other), key=lambda point: point[1])
            ends = [
                above + (below - above) * min(1.0, depth / (bottom - lane))
                for depth in (look.words - 12, look.words + 5)
            ]
            spans.append((min(ends), max(ends)))
    return spans


def _free(taken: Iterable[_Span], left: float, right: float) -> list[_Span]:
    """What the spans leave between two margins, with some air beside them."""

    gaps, at = [], left
    for begin, end in sorted(taken):
        gaps.append((at, min(begin - _CLEAR, right)))
        at = max(at, end + _CLEAR)
    gaps.append((at, right))
    return [(begin, end) for begin, end in gaps if end > begin]


def _beside(begin: float, end: float, long: float, gaps: list[_Span]) -> float | None:
    """Where the words for a stretch begin: with it, or so that they end with it.

    If something is in the way at that very point, the marker for one, they stand as near to
    the beginning as they can, but always under a part of the stretch.
    """

    near = [gap for gap in gaps if gap[0] < end and gap[1] > begin]
    for x in (begin, end - long, *(min(max(begin, one), other - long) for one, other in near)):
        if any(one <= x and x + long <= other for one, other in near):
            return x
    return None


def _find_place(
    text: str, choices: tuple[list[_Span], ...], left: float, right: float
) -> tuple[Block, float]:
    """A name, and where it begins.

    It stands at the right end of its line, or at the left end, or between two
    things that cross it: in the first of the ``choices`` that has room for all of
    it. One that is too long everywhere is cut. Where nearly everything is crossed,
    it stands at the right end, over the lines.
    """

    def begins(begin: float, end: float, long: float) -> float:
        return begin if begin == left and end != right else end - long

    whole = typeset(text, _LABEL)
    for gaps in choices:
        for begin, end in sorted(gaps, key=lambda gap: (gap[1] != right, gap[0] != left, -gap[0])):
            if end - begin >= whole.width:
                return whole, begins(begin, end, whole.width)
    begin, end = max(choices[-1], key=lambda gap: gap[1] - gap[0], default=(left, left))
    if end - begin < _LEAST:
        begin, end = left, right
    short = typeset(text, _LABEL, end - begin, most=1)
    return short, begins(begin, end, short.width)


class Hours(QWidget):
    """Only the hours, once for a list of days that share them."""

    def __init__(self, table: Table) -> None:
        super().__init__()
        self._table = table

    def set_table(self, table: Table) -> None:
        if table != self._table:
            self._table = table
            self.update()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, _HOUR.line)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        drawing = lay_out(self._table, Frame(width=self.width(), top=0, gap=0))
        with QPainter(self) as painter:
            for x, label in drawing.ticks:
                block = typeset(label, _HOUR)
                # The first and the last stay inside.
                at = min(max(0.0, x - block.width / 2), self.width() - block.width)
                block.draw(painter, at, 0, palette_of(self).ink_3)


def shape_of(drawing: Drawing) -> QPainterPath:
    """The day's line as one thing to fill, with its weight."""

    shape = QPainterPath()
    shape.setFillRule(Qt.FillRule.WindingFill)
    for body in drawing.bodies:
        shape.addPolygon(QPolygonF([QPointF(*point) for point in body]))
        shape.closeSubpath()
    return shape
