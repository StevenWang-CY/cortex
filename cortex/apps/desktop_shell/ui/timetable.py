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

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QHelpEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QLabel, QToolTip, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.motion import FirstLook, Slide
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.layer import Layer
from cortex.apps.desktop_shell.ui.tip import formatted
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
    """How far below a line stands why it is underlined. 0 where that has no room."""
    names: float
    """How far below the middle of a line its name stands: capitals are as high above it as below."""
    hours: bool = True


Size = Literal["page", "window", "small"]

LOOKS: Final[dict[Size, _Look]] = {
    "page": _Look(
        gap=76, stroke=5.4, under=8.2, band=13, ring=5, head=62.5, foot=35.5, words=23.5, names=4.5
    ),
    "window": _Look(
        gap=46, stroke=3.6, under=6.3, band=8, ring=3.2, head=46.5, foot=27.5, words=0, names=4.5
    ),
    # One of many beside each other: the lines alone.
    "small": _Look(
        gap=14, stroke=1.9, under=0, band=0, ring=0, head=6.5, foot=7.5, words=0, names=0, hours=False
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
_HOURS: Final = 24
"""How much of the top the labels of the hours take."""
_NEAR: Final = 9
"""So near to a ring the pointer has to come to read when Cortex spoke."""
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
        """``margin`` is kept free at both ends. The Macs' lines run on to the edge, and if there are
        several, each has its name before it."""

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
        self._tell_what_was_cut()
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
        """Let the line run from where the day began to where it is now, when somebody sees ``day``
        for the first time. Each ring comes with the line, and every word is there before it.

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
            names=[typeset(lane.label, _LABEL).width for lane in self._table.lanes] if look.names else (),
        )

    def _names(self, drawing: Drawing) -> list[tuple[Block, float]]:
        """The name of each Mac, and the middle of its line. One Mac alone needs none."""

        if not drawing.begin:
            return []
        whole = [typeset(lane.label, _LABEL) for lane in self._table.lanes]
        return [
            (one if one.width <= drawing.room else typeset(lane.label, _LABEL, drawing.room, most=1), y)
            for one, lane, y in zip(whole, self._table.lanes, drawing.lanes, strict=True)
        ]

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
        for hour, x in self._hours(drawing):
            hour.draw(painter, x, 0, palette.ink_3)
        for time, x in self._time(drawing):
            time.draw(painter, x, 0, palette.ink)
        if now is not None and not self._held:
            painter.fillRect(QRectF(now - look.band / 2, top, look.band, bottom - top), palette.mark)
        for box in meant:
            painter.fillRect(box, palette.mark)
        for y in drawing.lanes:
            line = palette.rule if self._size == "small" else palette.lane
            painter.fillRect(QRectF(drawing.begin, math.floor(y), self.width() - drawing.begin, 1), line)
        for lane, (name, y) in zip(self._table.lanes, self._names(drawing), strict=False):
            ink = palette.ink_2 if lane.here else palette.ink_3
            name.draw(painter, self._margin, y + look.names - _LABEL.baseline, ink)

        come = _come_to(drawing, shown) if shown < 1 else math.inf
        painter.save()
        if shown < 1:
            painter.setClipRect(QRectF(0, 0, come, height))
        self._draw_line(painter, drawing, palette.ink)
        for box in meant:
            painter.setClipRect(box)
            self._draw_line(painter, drawing, palette.on_mark)
        painter.restore()

        for x in self._bars(drawing):
            painter.fillRect(QRectF(x, top, look.band * _BAR, bottom - top), palette.ink)
        if look.ring:
            painter.setPen(QPen(palette.ink, look.ring * 0.42))
            painter.setBrush(ground_of(self))
            for middle in self._rings(drawing):
                if middle.x() <= come:
                    painter.drawEllipse(middle, look.ring, look.ring)
        for words, x, y in self._reasons(drawing):
            words.draw(painter, x, y, palette.ink_2, halo=ground_of(self))

    def _rings(self, drawing: Drawing) -> list[QPointF]:
        """Where the middle of each is. One at the moment of a pause stands beside the bars: on the
        first it would be a keyhole."""

        look, bars = self._look, self._bars(drawing)
        free = bars[0] - 1.7 * look.ring if bars else math.inf
        return [QPointF(min(x, free), y - look.gap * 0.27) for x, y in drawing.marks]

    def _bars(self, drawing: Drawing) -> tuple[float, ...]:
        """Where each of the two bars of a pause begins. The day's line ends at the first. The second
        stands where the pause is over. As long as nobody knows when, it is as on a pause key."""

        if not self._held or drawing.now is None:
            return ()
        wide = self._look.band * _BAR
        return drawing.now - wide, max(drawing.now + wide, drawing.agreed[0] if drawing.agreed else 0)

    def _time(self, drawing: Drawing) -> list[tuple[Block, float]]:
        """When a pause is over, if that is known, and where the words begin: over its bar."""

        bars = self._bars(drawing)
        if not bars or drawing.agreed is None or not self._look.hours:
            return []
        time = typeset(drawing.agreed[1], _HOUR)
        over = bars[1] + self._look.band * _BAR / 2 - time.width / 2
        return [(time, min(over, self.width() - _CLEAR - time.width))]

    def _hours(self, drawing: Drawing) -> list[tuple[Block, float]]:
        """Each hour, and where its words begin: over its line. One that would touch the time at
        which a pause is over gives way to it."""

        hours = [(typeset(label, _HOUR), x) for x, label in drawing.ticks if self._look.hours]
        found = [(hour, x - hour.width / 2) for hour, x in hours]
        for time, at in self._time(drawing):
            found = [
                (hour, x) for hour, x in found
                if x + hour.width + 2 * _CLEAR <= at or at + time.width + 2 * _CLEAR <= x
            ]
        return found

    def _draw_line(self, painter: QPainter, drawing: Drawing, ink: QColor) -> None:
        """Where the person was, and what was hard going."""

        painter.fillPath(shape_of(drawing), ink)
        for begin, end, y, _ in drawing.underlined:
            painter.fillRect(QRectF(begin, math.floor(y), end - begin, 1), ink)

    def _reasons(self, drawing: Drawing) -> list[tuple[Block, float, float]]:
        """Why something is underlined, set, and where that begins."""

        look, found = self._look, list[tuple[Block, float, float]]()
        left, right = drawing.hours
        for y in drawing.lanes if look.words else ():
            taken = _in_the_way(drawing, y, look)
            for begin, end, at, why in drawing.underlined:
                if not y < at < y + look.gap:
                    continue
                words = typeset(why, _LABEL)
                x = _beside(begin, end, words.width, _free(taken, left + _EDGE, right - _EDGE))
                if x is not None:
                    found.append((words, x, y + look.words - _LABEL.baseline))
                    taken.append((x, x + words.width))
        return found

    def _cut_names(self) -> list[tuple[str, QRect]]:
        """The whole of each name that was cut, and where it stands."""

        names = zip(self._table.lanes, self._names(self.drawing()), strict=False)
        return [
            (lane.label, QRect(self._margin, round(y) - _LABEL.line // 2, math.ceil(name.width), _LABEL.line))
            for lane, (name, y) in names if name.cut
        ]

    def _when_it_spoke(self) -> list[tuple[str, QRect]]:
        """What a pointer reads at each ring, and where."""

        if not self._look.ring:
            return []
        return [
            (mark.said, QRect(round(ring.x()) - _NEAR, round(ring.y()) - _NEAR, 2 * _NEAR, 2 * _NEAR))
            for mark, ring in zip(self._table.marks, self._rings(self.drawing()), strict=True) if mark.said
        ]

    def _tell_what_was_cut(self) -> None:
        """macOS reads that out to those who listen. A pointer finds each name where it stands."""

        self.setToolTip("; ".join(whole for whole, _ in self._cut_names()))

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_what_was_cut()

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        if not isinstance(event, QHelpEvent) or event.type() is not QEvent.Type.ToolTip:
            return super().event(event)
        for whole, box in (*self._cut_names(), *self._when_it_spoke()):
            if box.contains(event.pos()):
                QToolTip.showText(event.globalPos(), formatted(whole), self, box)
                return True
        event.ignore()
        return False


def _come_to(drawing: Drawing, shown: float) -> float:
    """How far a line has come that draws itself. It runs over its own hours and over no others:
    nobody could see where it is there."""

    ends = [x for line in drawing.lines for x, _ in line]
    return min(ends) + (max(ends) - min(ends)) * shown if ends else 0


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
