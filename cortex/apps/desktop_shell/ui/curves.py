"""What the camera has read today: a few lines under each other, over the same hours.

Each goes around a thin line, which is what is usual for this person. The hours are those of the line of
the day, so that the two can be read together.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.layer import Layer
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.libs.schemas.views import Curve, SeenDay

FIVE_MS: Final = 300_000
_HOURS: Final = 26
"""How much of the top the names of the hours take."""
_WORDS: Final = 26
"""The line of words above each curve,"""
_ROOM: Final = 48
"""the room that the curve has,"""
_GAP: Final = 16
"""and what is free before the next."""
_THICK: Final = 1.8
_BRIDGED: Final = 2
"""So many five minutes in which nobody could tell do not break a line."""

_HOUR, _NAME = face("hour"), face("body")


class Curves(QLabel):
    """Drawn once and kept as a picture, as the line of a day is."""

    def __init__(self, *, margin: int = 0) -> None:
        """``margin`` is kept free at both ends, for the names of the first and the last hour."""

        super().__init__()
        self._margin = margin
        self._day: SeenDay | None = None
        self._layer = Layer(self, self._draw)
        # A label with a picture is announced as a picture, a plain widget not at all.
        self.setPixmap(QPixmap(1, 1))

    def tell(self, day: SeenDay | None) -> None:
        if day == self._day:
            return
        taller = _height(day) != _height(self._day)
        self._day = day
        self.setAccessibleName(
            " ".join(f"{curve.name}: {curve.said}." for curve in day.curves) if day is not None else ""
        )
        self._layer.forget()
        if taller:
            self.updateGeometry()
        self.update()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, _height(self._day))

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, _height(self._day))

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self._layer.picture())

    # -- drawing ------------------------------------------------------------

    def across(self, at: int) -> float:
        """How far to the right this moment is."""

        assert self._day is not None
        part = (at - self._day.start) / max(1, self._day.end - self._day.start)
        return self._margin + part * (self.width() - 2 * self._margin)

    def _draw(self, painter: QPainter) -> None:
        if self._day is None:
            return
        palette = palette_of(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for tick in self._day.ticks:
            hour = typeset(tick.label, _HOUR)
            hour.draw(painter, self.across(tick.at) - hour.width / 2, 0, palette.ink_3)
        for place, curve in enumerate(self._day.curves):
            top = _HOURS + place * (_WORDS + _ROOM + _GAP)
            typeset(curve.name, _NAME).draw(painter, 0, top, palette.ink)
            said = typeset(curve.said, _NAME)
            said.draw(painter, self.width() - said.width, top, palette.ink_2)
            top += _WORDS
            for tick in self._day.ticks:
                painter.fillRect(QRectF(math.floor(self.across(tick.at)), top, 1, _ROOM), palette.rule)
            usual = math.floor(top + _ROOM * (1 - curve.usual / 100))
            painter.fillRect(QRectF(0, usual, self.width(), 1), palette.lane)
            pen = QPen(palette.ink, _THICK)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            for line in self._lines(curve, top):
                if len(line) == 1:
                    painter.drawPoint(line[0])
                else:
                    painter.drawPolyline(QPolygonF(line))

    def _lines(self, curve: Curve, top: float) -> list[list[QPointF]]:
        """One for each stretch without a long hole."""

        assert self._day is not None
        found: list[list[QPointF]] = []
        last = -math.inf
        for place, height in enumerate(curve.heights):
            if height is None:
                continue
            if place - last > _BRIDGED + 1:
                found.append([])
            last = place
            middle = self._day.first + place * FIVE_MS + FIVE_MS // 2
            found[-1].append(QPointF(self.across(middle), top + _ROOM * (1 - height / 100)))
        return found


def _height(day: SeenDay | None) -> int:
    curves: Sequence[Curve] = day.curves if day is not None else ()
    return _HOURS + len(curves) * (_WORDS + _ROOM) + max(0, len(curves) - 1) * _GAP + 2


__all__ = ["Curves"]
