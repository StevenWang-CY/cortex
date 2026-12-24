"""Words that grow with the screen, because one leans back from it."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BUTTON_HEIGHT
from cortex.apps.desktop_shell.theme.palette import Ink, mix, palette_of
from cortex.apps.desktop_shell.theme.typeface import Face, Role, face
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText

_LARGEST: Final = 84
"""Of a first line, in pixels, on any screen."""


def share_of(width: int, height: int) -> float:
    """How many times larger than in a window words are on a screen of this size."""

    return min(max(1.0, min(width / 1190, height / 745)), _LARGEST / face("lead").size)


def _grown(role: Role, share: float) -> Face:
    plain = face(role)
    return replace(plain, size=round(plain.size * share), line=round(plain.line * share))


class LargeText(LiveText):
    def __init__(self, text: str, role: Role, ink: Ink, *, aloud: bool = False) -> None:
        self._role: Role = role
        super().__init__(text, role, ink, aloud=aloud)

    def grow(self, share: float) -> None:
        self._face = _grown(self._role, share)
        self.updateGeometry()
        self.update()


class LargeButton(Button):
    """Plain, and in the voice, as everything else on such a screen."""

    def grow(self, share: float) -> None:
        self._face = _grown("label", share)
        self._height = max(BUTTON_HEIGHT, self._face.line + 12)
        self.updateGeometry()
        self.update()


class LargeSwitch(Switch):
    """The same switch. That one knows a single size, so here it is drawn once more."""

    _share = 1.0

    def grow(self, share: float) -> None:
        self._share = share
        self.updateGeometry()
        self.update()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        usual = super().sizeHint()
        return QSize(math.ceil(usual.width() * self._share), math.ceil(usual.height() * self._share))

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, at = palette_of(self), self._knob.at
        colour = mix(palette.ink, palette.ink_3, at)
        filling = QColor(colour)
        filling.setAlphaF(at)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(self._share, self._share)
            painter.setPen(QPen(colour, 1.5))
            painter.drawRoundedRect(QRectF(0.75, 0.75, 32.5, 18.5), 9.25, 9.25)
            painter.setBrush(filling)
            painter.drawEllipse(QPointF(10 + 14 * at, 10), 4.75, 4.75)
