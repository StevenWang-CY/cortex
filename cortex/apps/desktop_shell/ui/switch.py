"""On or off, at once."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import round_ends
from cortex.apps.desktop_shell.theme.motion import Slide
from cortex.apps.desktop_shell.theme.palette import mix, palette_of
from cortex.apps.desktop_shell.ui.pressable import Pressable

_WIDTH: Final = 34
_HEIGHT: Final = 20
_PEN: Final = 1.5
_KNOB: Final = 5.5
_INSET: Final = _PEN + 3 + _KNOB


class Switch(Pressable):
    """A filled knob at the right is on, an empty one at the left is off.

    ``clicked`` tells what a person did; ``setChecked`` only shows how things are.
    """

    def __init__(self, on: bool = False) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self._knob = Slide(self, lambda _: self.update(), at=float(on))
        self.toggled.connect(lambda on: self._knob.settle(float(on)))
        self.setCursor(Qt.CursorShape.ArrowCursor)

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_WIDTH, _HEIGHT)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, at = palette_of(self), self._knob.at
        colour = mix(palette.ink, palette.ink_3, at) if self.isEnabled() else palette.lane
        filling = QColor(colour)
        filling.setAlphaF(at)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(colour, _PEN))
            half = _PEN / 2
            ends = round_ends(_HEIGHT) - half
            painter.drawRoundedRect(QRectF(half, half, _WIDTH - _PEN, _HEIGHT - _PEN), ends, ends)
            painter.setBrush(filling)
            centre = QPointF(_INSET + at * (_WIDTH - 2 * _INSET), _HEIGHT / 2)
            painter.drawEllipse(centre, _KNOB - half, _KNOB - half)
