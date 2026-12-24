"""The person's own breath: a thin line through the same picture as the one to follow."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.views.breathing.line import Line
from cortex.apps.desktop_shell.views.breathing.trail import OVER, Piece, Trail

_THIN: Final = 1.6


class SecondLine(QWidget):
    """Lies under the line to follow, and is higher than that by the room for a deep breath.

    Only the few pieces that come and go are drawn again. Where the breath could not be seen,
    there is none.
    """

    def __init__(self, screen: QWidget) -> None:
        super().__init__(screen)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._trail = Trail()
        self._thin = _THIN
        self._low = self._high = 0.0

    def lie_under(self, first: Line, share: float) -> None:
        """Take the place that belongs to where ``first`` is now. ``share`` as for all words."""

        self._thin = _THIN * share
        low, high = first.height_at(0), first.height_at(1)
        more = round(OVER * (low - high))
        self._low, self._high = low + more, high + more
        self.setGeometry(first.geometry().adjusted(0, -more, 0, more))
        self.stackUnder(first)

    def hear(self, points: Iterable[tuple[float, float | None]]) -> None:
        self._trail.hear(points)

    def show_at(self, seconds: float) -> None:
        for piece in self._trail.go_on(seconds):
            self.update(self._around(piece))

    def wipe(self) -> None:
        self._trail = Trail()
        self.update()

    # -- drawing -----------------------------------------------------------

    def _from(self, piece: Piece) -> QPointF:
        return self._place(piece.x, piece.y)

    def _to(self, piece: Piece) -> QPointF:
        return self._place(piece.to_x, piece.to_y)

    def _place(self, x: float, y: float) -> QPointF:
        return QPointF(x * self.width(), self._low + y * (self._high - self._low))

    @property
    def _reach(self) -> float:
        """How far from its middle the line may leave a trace."""

        return self._thin / 2 + 1

    def _around(self, piece: Piece) -> QRect:
        reach, box = self._reach, QRectF(self._from(piece), self._to(piece)).normalized()
        return box.adjusted(-reach, -reach, reach, reach).toAlignedRect()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        box, width, reach = event.rect(), max(1, self.width()), self._reach
        left, right = (box.left() - reach) / width, (box.right() + 1 + reach) / width
        path, last = QPainterPath(), None
        for piece in self._trail.pieces:
            if piece.to_x < left or piece.x > right:
                continue
            if (piece.x, piece.y) != last:
                path.moveTo(self._from(piece))
            path.lineTo(self._to(piece))
            last = piece.to_x, piece.to_y
        if last is None:
            # The dot moves many times a second, and there is nothing under it.
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.strokePath(path, QPen(
                palette_of(self).ink_2, self._thin, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin
            ))
