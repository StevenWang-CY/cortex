"""Lines with stops: the steps of a suggestion, and the way through the first run."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.motion import Slide
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Column, present, room_beside
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.places import Place
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset

Filling = Literal["open", "half", "full", "failed", "unsure"]
_FULL: Final[dict[Filling, float]] = {"open": 0.0, "half": 0.45, "full": 1.0, "failed": 0.0, "unsure": 0.0}


@dataclass(frozen=True, slots=True)
class Stop:
    """One change. The ring is full once the change is there, half while it is being made. One that
    did not work has a stroke through it, and where nobody can tell, it is broken."""

    id: str
    text: str
    where: str = ""
    filling: Filling = "open"
    spoken: str = ""
    """How it stands, for those who cannot see the ring: "done"."""


# -- the steps of a suggestion ----------------------------------------------

_TEXT: Final = face("row")
_WHERE: Final = face("small")
_PAD: Final = 8
COLUMN: Final = 22
"""Words that have a ring before them begin so far from the edge."""
_APART: Final = 12
_RADIUS: Final = 4.5
_PEN: Final = 1.6
_THREAD: Final = 1
_CENTRE: Final = QPointF(_RADIUS, _PAD + 6 + _RADIUS)
_STROKE: Final = QPointF(_RADIUS, -_RADIUS) / math.sqrt(2)
"""From the middle of a ring to where a stroke through it ends."""
_STRUCK_PEN: Final = 1.4
"""A ring with a stroke through it has less room inside, so it is a little thinner."""
_ARC: Final = 60
"""Degrees that each quarter of a broken ring has left."""


class Stops(Group):
    """Rings fill one after the other, and empty in the opposite order."""

    def __init__(self, what: str) -> None:
        super().__init__(what)
        self._column = Column(self)
        self.steps: list[_Step] = []

    def set_stops(self, stops: Sequence[Stop]) -> None:
        if [step.stop.id for step in self.steps] != [stop.id for stop in stops]:
            self._begin_again(stops)
            return
        waiting = []
        for step, stop in zip(self.steps, stops, strict=True):
            step.set_stop(stop)
            goal = _FULL[stop.filling]
            if step.ring.at != goal:
                waiting.append((step, goal))
        coming = [(step, goal) for step, goal in waiting if goal > step.ring.at]
        going = [(step, goal) for step, goal in reversed(waiting) if goal < step.ring.at]
        self._fill(going + coming)

    def _begin_again(self, stops: Sequence[Stop]) -> None:
        for step in self.steps:
            step.hide()
            step.deleteLater()
        last = len(stops) - 1
        self.steps = [_Step(stop, first=at == 0, last=at == last) for at, stop in enumerate(stops)]
        self._column.set_parts(self.steps)
        present(self, bool(stops))

    def _fill(self, waiting: list[tuple[_Step, float]]) -> None:
        for step, _ in waiting[1:]:
            step.ring.jump(step.ring.at)
        if waiting:
            (step, goal), rest = waiting[0], waiting[1:]
            step.ring.settle(goal, then=lambda: self._fill(rest))


class _Step(QLabel):
    def __init__(self, stop: Stop, *, first: bool, last: bool) -> None:
        super().__init__()
        self.stop = stop
        self._first, self._last = first, last
        self.ring = Slide(self, lambda _: self.update(), at=_FULL[stop.filling])
        self._name()

    def set_stop(self, stop: Stop) -> None:
        if stop != self.stop:
            self.stop = stop
            self._name()
            self._tell_the_rest()
            self.updateGeometry()
            self.update()

    def _name(self) -> None:
        said = (self.stop.text, self.stop.where, self.stop.spoken)
        self.setAccessibleName(", ".join(part for part in said if part))

    # -- layout -------------------------------------------------------------

    def _beside(self, width: int) -> bool:
        """Whether the place fits beside the text. Otherwise it goes under it."""

        text, where = natural_width(self.stop.text, _TEXT), natural_width(self.stop.where, _WHERE)
        return where <= room_beside(text, width - COLUMN, _APART)

    def _text(self, width: int) -> Block:
        room = width - COLUMN
        if self.stop.where and self._beside(width):
            room -= math.ceil(natural_width(self.stop.where, _WHERE)) + _APART
        return typeset(self.stop.text, _TEXT, max(1, room))

    def _where(self, width: int) -> Block:
        """The end of an address says whose it is. So the beginning gives way, if any of it must."""

        if self._beside(width):
            return typeset(self.stop.where, _WHERE)
        return typeset(QFontMetricsF(_WHERE.font).elidedText(
            self.stop.where, Qt.TextElideMode.ElideLeft, width - COLUMN
        ), _WHERE)

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        below = _WHERE.line if self.stop.where and not self._beside(width) else 0
        return self._text(width).height + below + 2 * _PAD

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        width = COLUMN + natural_width(self.stop.text, _TEXT) + _APART + natural_width(self.stop.where, _WHERE)
        return QSize(math.ceil(width), _TEXT.line + 2 * _PAD)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(COLUMN + 4 * _TEXT.size, _TEXT.line + 2 * _PAD)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_the_rest()

    def _tell_the_rest(self) -> None:
        shown = self._where(self.width()).lines
        show_whole(self, self.stop.where, cut=bool(self.stop.where) and shown != (self.stop.where,))

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, stop, width = palette_of(self), self.stop, self.width()
        text = self._text(width)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            above = _CENTRE.y() if self._first else 0.0
            below = _CENTRE.y() if self._last else float(self.height())
            painter.fillRect(
                QRectF(_CENTRE.x() - _THREAD / 2, above, _THREAD, below - above), palette.ink
            )
            self._draw_ring(painter)
            text.draw(painter, COLUMN, _PAD, palette.ink)
            if not stop.where:
                return
            where = self._where(width)
            if self._beside(width):
                y = _PAD + _TEXT.baseline - _WHERE.baseline
                where.draw(painter, width - where.width, y, palette.ink_3)
            else:
                where.draw(painter, COLUMN, _PAD + text.height, palette.ink_3)


    def _draw_ring(self, painter: QPainter) -> None:
        palette, kind = palette_of(self), self.stop.filling
        ink = palette.ink_2 if kind in ("failed", "unsure") else palette.ink
        pen = _STRUCK_PEN if kind == "failed" else _PEN
        draw_ring(painter, _CENTRE, _RADIUS, pen, ink, ground_of(self), self.ring.at, broken=kind == "unsure")
        if kind == "failed":
            painter.setPen(QPen(ink, pen, c=Qt.PenCapStyle.FlatCap))
            painter.drawLine(_CENTRE - _STROKE, _CENTRE + _STROKE)


def draw_stop(painter: QPainter, middle: float, ink: QColor, ground: QColor, filled: float) -> None:
    """The ring of a step at the beginning of a line, whose ``middle`` is so far down."""

    draw_ring(painter, QPointF(_RADIUS, middle), _RADIUS, _PEN, ink, ground, filled)


def draw_ring(
    painter: QPainter, centre: QPointF, radius: float, pen: float, ink: QColor, ground: QColor,
    filled: float, *, broken: bool = False,
) -> None:
    """A ring, and in it as much ink as there is of the change."""

    edge = radius - pen / 2
    painter.setPen(QPen(ground if broken else ink, pen))
    painter.setBrush(ground)
    painter.drawEllipse(centre, edge, edge)
    if broken:
        painter.setPen(QPen(ink, pen, c=Qt.PenCapStyle.FlatCap))
        box = QRectF(centre.x() - edge, centre.y() - edge, 2 * edge, 2 * edge)
        for quarter in range(4):
            painter.drawArc(box, 16 * (90 * quarter + 45 - _ARC // 2), 16 * _ARC)
    if filled:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(centre, radius * filled, radius * filled)


# -- the way through the first run ------------------------------------------

_PITCH: Final = 46
_BIG: Final = 7.0
_HALO: Final = 5
_FROM_LEFT: Final = _HALO + _BIG


class Route(Group):
    """One stop for each question. Any of them can be passed, and gone back to."""

    chosen = Signal(int)

    def __init__(self, names: Sequence[str], what: str) -> None:
        super().__init__(what)
        self.stops = [_Station(name, first=at == 0, last=at == len(names) - 1) for at, name in enumerate(names)]
        Column(self).set_parts(self.stops)
        for index, stop in enumerate(self.stops):
            stop.clicked.connect(lambda _=False, at=index: self._go(at))
        self.show_at(0, done=())

    @property
    def here(self) -> int:
        return self._here

    @property
    def baseline(self) -> int:
        """Of the first name."""

        return (_PITCH - _TEXT.line) // 2 + _TEXT.baseline

    def show_at(self, here: int, done: Sequence[int]) -> None:
        """Where the person is, and which questions are answered."""

        self._here = here
        for index, stop in enumerate(self.stops):
            stop.set_standing(index in done, line_done=index in done and index + 1 <= here)
        self.stops[here].be_here()

    def _go(self, index: int) -> None:
        if index != self._here:
            self._here = index
            self.chosen.emit(index)


class _Station(Place):
    def __init__(self, name: str, *, first: bool, last: bool) -> None:
        super().__init__(name, _PITCH, heaviest=_TEXT, before=math.ceil(_FROM_LEFT) + 22)
        self._first, self._last = first, last
        self._done = self._line_done = False

    def set_standing(self, done: bool, *, line_done: bool) -> None:
        self._done, self._line_done = done, line_done
        self.setAccessibleName(f"{self.words}, done" if done else self.words)
        self.update()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, here = palette_of(self), self.isChecked()
        middle = _PITCH / 2
        ink = palette.ink if here or self._done else palette.ink_3
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._draw_line(painter, middle)
            centre = QPointF(_FROM_LEFT, middle)
            if here:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.mark)
                painter.drawEllipse(centre, _BIG + _HALO, _BIG + _HALO)
            draw_ring(painter, centre, _BIG, 2, ink, ground_of(self), float(self._done))
            colour = palette.ink if here or self.hovered else palette.ink_2 if self._done else palette.ink_3
            y = middle - _TEXT.line / 2
            self.set_in(_TEXT).draw(painter, _FROM_LEFT + 22, y, colour)

    def _draw_line(self, painter: QPainter, middle: float) -> None:
        palette = palette_of(self)
        before = self._previous()
        parts = []
        if before is not None:
            parts.append((0.0, middle, before._line_done))
        if not self._last:
            parts.append((middle, float(_PITCH), self._line_done))
        for top, bottom, done in parts:
            thick = 4 if done else 2
            painter.fillRect(
                QRectF(_FROM_LEFT - thick / 2, top, thick, bottom - top),
                palette.ink if done else palette.rule,
            )

    def _previous(self) -> _Station | None:
        route = self.parentWidget()
        if self._first or not isinstance(route, Route):
            return None
        return route.stops[route.stops.index(self) - 1]
