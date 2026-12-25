"""What the camera sees of somebody, as lines between points. There is no picture behind them."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Final

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.motion import Slide, reduced
from cortex.apps.desktop_shell.theme.palette import palette_of

Points = Sequence[tuple[float, float]]

SIZE: Final = QSize(240, 180)
WIDE: Final = 640
"""Of the picture in which the points were found."""
_SHOWN: Final = QRectF(120, 60, 400, 300)
"""This part of it is drawn. Whoever sits at a desk is in it, and nearer than in the whole."""
_STEP_MS: Final = 170
"""From one set of points to the next. They come six times a second, and between two of them the lines
go on, or a face would jump."""
_GONE_MS: Final = 1_500
"""Without a word for so long, and there is no face any more."""
_THICK: Final = 1.8
_LINES: Final = (
    # As Vision numbers its 76 points, and whether the last is joined to the first.
    (range(59, 76), False),
    ((0, 4, 5, 1, 3, 2), True),
    ((7, 11, 12, 8, 10, 9), True),
    ((46, 47, 48, 49), False),
    ((54, 53, 52, 51, 50), False),
    ((27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 26), True),
)
_BROWS: Final = (((19, 14), (18, 15), (17, 16)), ((25, 20), (24, 21), (23, 22)))
"""Each is an outline of six points. One line in the middle of it is a brow."""
_PUPILS: Final = (6, 13)


class Face(QLabel):
    """``tell`` gets the points as they come. It is drawn as in a mirror: whoever leans to the left
    sees it go to the left."""

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # A label with a picture is announced as a picture, a plain widget not at all.
        self.setPixmap(QPixmap(1, 1))
        self.setAccessibleName("Your face as the camera sees it, drawn as a few lines")
        self._from: list[QPointF] = []
        self._to: list[QPointF] = []
        self._on_the_way = 1.0
        self._walk = QVariantAnimation(self, duration=_STEP_MS, startValue=0.0, endValue=1.0)
        self._walk.setEasingCurve(QEasingCurve.Type.Linear)
        self._walk.valueChanged.connect(self._go)
        self._there = Slide(self, lambda _: self.update())
        self._late = QTimer(self, singleShot=True, interval=_GONE_MS)
        self._late.timeout.connect(self.let_go)

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return SIZE

    @property
    def is_there(self) -> bool:
        return bool(self._to)

    def tell(self, points: Points) -> None:
        if not points:
            self.let_go()
            return
        now = [QPointF(WIDE - x, y) for x, y in points]
        self._late.start()
        self._from = self._at() if len(self._to) == len(now) else now
        self._to = now
        self._there.settle(1.0)
        self._walk.stop()
        if reduced() or not self.isVisible():
            self._go(1.0)
        else:
            self._walk.start()

    def let_go(self) -> None:
        """There is no face, or the camera is closed."""

        self._late.stop()
        self._walk.stop()
        self._there.leave(0.0, self._forget)

    def _forget(self) -> None:
        self._from, self._to = [], []
        self.update()

    def _go(self, way: float) -> None:
        self._on_the_way = way
        self.update()

    def _at(self) -> list[QPointF]:
        """Where each point is just now."""

        way = self._on_the_way
        return [one * (1 - way) + other * way for one, other in zip(self._from, self._to, strict=True)]

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._to:
            return
        colour, scale = palette_of(self).ink, self.width() / _SHOWN.width()
        points = self._at()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setOpacity(self._there.at)
            painter.setClipRect(self.rect())
            painter.scale(scale, scale)
            painter.translate(-_SHOWN.topLeft())
            pen = QPen(colour, _THICK / scale)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            for places, closed in _LINES:
                painter.drawPath(_curve([points[place] for place in places], closed=closed))
            pen.setWidthF(1.6 * _THICK / scale)
            painter.setPen(pen)
            for brow in _BROWS:
                painter.drawPath(
                    _curve([(points[one] + points[other]) / 2 for one, other in brow], closed=False)
                )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            for place in _PUPILS:
                middle, wide = points[place], 1.5 * _THICK / scale
                painter.drawEllipse(QRectF(middle.x() - wide / 2, middle.y() - wide / 2, wide, wide))


def _curve(points: list[QPointF], *, closed: bool) -> QPainterPath:
    """A soft line that passes the middle between each two of them. An open one begins and ends at
    its ends."""

    path = QPainterPath()
    if closed:
        points = [*points, points[0], points[1]]
        path.moveTo((points[0] + points[1]) / 2)
        for corner, after in pairwise(points[1:]):
            path.quadTo(corner, (corner + after) / 2)
        path.closeSubpath()
        return path
    path.moveTo(points[0])
    for corner, after in pairwise(points[1:-1]):
        path.quadTo(corner, (corner + after) / 2)
    path.quadTo(points[-2], points[-1])
    return path


__all__ = ["SIZE", "Face"]
