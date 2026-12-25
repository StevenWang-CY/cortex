"""The mark: two lines, and somebody changing from one to the other.

The menu bar, the head of every window and the files in ``cortex/assets/icons``
all come from this one drawing.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.font_assets import asset_root
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import TIGHT
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.typeset import typeset

WIDTH: Final = 20
HEIGHT: Final = 16
UPPER: Final = 3.5
LOWER: Final = 12.5
LANES: Final = ((1.0, UPPER, 19.0), (1.0, LOWER, 19.0))
CHANGE: Final = ((1.0, UPPER), (6.5, UPPER), (13.5, LOWER), (19.0, LOWER))
_BARS: Final = (7.5, 12.5)


def draw_mark(painter: QPainter, box: QRectF, colour: QColor, *, held: bool = False) -> None:
    """Draw it into ``box``. ``held``: Cortex is paused, and two bars stand still."""

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(box.topLeft())
    painter.scale(box.width() / WIDTH, box.height() / HEIGHT)
    lane = QColor(colour)
    if not held:
        lane.setAlphaF(lane.alphaF() * 0.45)
    flat = Qt.PenCapStyle.FlatCap
    painter.setPen(QPen(lane, 1.8 if held else 1, c=flat))
    for left, y, right in LANES:
        painter.drawLine(QPointF(left, y), QPointF(right, y))
    if held:
        painter.setPen(QPen(colour, 2.4, c=flat))
        for x in _BARS:
            painter.drawLine(QPointF(x, UPPER), QPointF(x, LOWER))
    else:
        path = QPainterPath(QPointF(*CHANGE[0]))
        for point in CHANGE[1:]:
            path.lineTo(QPointF(*point))
        painter.strokePath(path, QPen(colour, 2.6, c=flat, j=Qt.PenJoinStyle.RoundJoin))
    painter.restore()


def menu_icon(*, held: bool = False) -> QIcon:
    """The mark for the menu bar. macOS gives it the colour of the bar it stands in."""

    icon = QIcon()
    for scale in ("", "@2x"):
        path = asset_root() / "icons" / f"{'paused' if held else 'menu'}Template{scale}.png"
        picture = QPixmap(str(path))
        if picture.isNull():
            # An app without a menu bar icon looks as if it had never started.
            raise RuntimeError(f"required picture is missing or broken: {path}")
        icon.addPixmap(picture)
    icon.setIsMask(True)
    return icon


class Brand(QLabel):
    """The mark and a name, at the head of a window."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self._held = False
        self._face = replace(face("row"), weight=620)

    @property
    def held(self) -> bool:
        return self._held

    def set_held(self, held: bool) -> None:
        if held != self._held:
            self._held = held
            self.update()

    @property
    def baseline(self) -> int:
        return self._face.baseline

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(WIDTH + TIGHT + int(typeset(self.text(), self._face).width) + 1, self._face.line)

    minimumSizeHint = sizeHint  # noqa: N815

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = palette_of(self)
        with QPainter(self) as painter:
            # The mark stands on the line, and its middle is the middle of the capitals.
            top = (self.height() - self._face.line) // 2
            box = QRectF(0, top + 3, WIDTH, HEIGHT)
            draw_mark(painter, box, palette.ink, held=self._held)
            typeset(self.text(), self._face).draw(painter, WIDTH + TIGHT, top, palette.ink)
