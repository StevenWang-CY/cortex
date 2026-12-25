"""The line to follow, and the dot that runs along it."""

from __future__ import annotations

import math
from typing import Final

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.layer import Layer
from cortex.apps.desktop_shell.views.breathing.model import BREATH, Place, where

_THICK: Final = 7
_DOT: Final = 11
_ROOM: Final = 16
"""Above the highest point and below the lowest, for the dot."""


class Line(QLabel):
    """All of one breath is there at once, so one sees what comes next. Only the dot is drawn
    again as it moves."""

    def __init__(self) -> None:
        super().__init__()
        # A label with a picture is announced as a picture, a plain widget not at all.
        self.setPixmap(QPixmap(1, 1))
        self.setAccessibleName("A line that rises and falls")
        self._place = where(0.0)
        self._curve = Layer(self, self._draw_curve)
        self.grow(1.0)

    def grow(self, share: float) -> None:
        """This is what one looks at, so it grows with the words."""

        self.dot = _DOT * share
        self._thick = round(_THICK * share)
        # Half a pixel more puts both edges of a line on whole ones that is an odd number thick.
        self._room = round(_ROOM * share) + self._thick % 2 / 2
        self._curve.forget()
        self.update()

    def go_to(self, place: Place) -> None:
        if place != self._place:
            before, self._place = self._place, place
            self.update(self._around(before))
            self.update(self._around(place))

    @property
    def smooth_for(self) -> float:
        """Seconds in which the dot goes a quarter of its width. If it goes farther from one
        picture to the next, one sees it jump: it has no blur, as what moves in a film has."""

        return self.dot / 2 / max(1, self.width()) * BREATH

    # -- drawing -----------------------------------------------------------

    def height_at(self, y: float) -> float:
        low, high = self.height() - self._room, self._room
        return low + (high - low) * y

    def _point(self, place: Place) -> QPointF:
        return QPointF(place.x * self.width(), self.height_at(place.y))

    def _centre(self, place: Place) -> QPointF:
        """Of the dot. At the edges, where the line is flat, it waits for a tenth of a second and
        is never cut in half."""

        at = self._point(place)
        return QPointF(min(max(at.x(), self.dot), self.width() - self.dot), at.y())

    def _around(self, place: Place) -> QRect:
        centre, reach = self._centre(place), self.dot + 1
        return QRectF(centre.x() - reach, centre.y() - reach, 2 * reach, 2 * reach).toAlignedRect()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(0, 0, self._curve.picture())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette_of(self).mark)
            painter.setOpacity(self._place.seen)
            painter.drawEllipse(self._centre(self._place), self.dot, self.dot)

    def _draw_curve(self, painter: QPainter) -> None:
        palette = palette_of(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(QRectF(0, math.floor(self.height_at(0)), self.width(), 1), palette.lane)
        path = QPainterPath(self._point(where(0.0)))
        steps = max(2, self.width() // 4)
        for step in range(1, steps + 1):
            # The very end belongs to this breath, not to the next one.
            path.lineTo(self._point(where(min(step / steps, 1 - 1e-9) * BREATH)))
        painter.strokePath(path, QPen(
            palette.ink, self._thick, c=Qt.PenCapStyle.FlatCap, j=Qt.PenJoinStyle.RoundJoin
        ))
