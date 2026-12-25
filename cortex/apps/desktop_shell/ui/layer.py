"""A drawing that is kept as a picture."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of


class Layer:
    """Drawn once and then only copied, for as long as it would look the same.

    Another size, another screen and other colours it notices by itself. When
    something else changes what is to be seen, its widget says ``forget``.
    """

    def __init__(self, owner: QWidget, draw: Callable[[QPainter], None]) -> None:
        self._owner = owner
        self._draw = draw
        self._kept = QPixmap()
        self._drawn_for: tuple[object, ...] | None = None

    def forget(self) -> None:
        self._drawn_for = None

    def picture(self) -> QPixmap:
        owner, scale = self._owner, self._owner.devicePixelRatioF()
        wanted = (owner.size(), scale, palette_of(owner), ground_of(owner).rgba())
        if wanted != self._drawn_for:
            self._kept = QPixmap(owner.size() * scale)
            self._kept.setDevicePixelRatio(scale)
            self._kept.fill(Qt.GlobalColor.transparent)
            with QPainter(self._kept) as painter:
                self._draw(painter)
            self._drawn_for = wanted
        return self._kept
