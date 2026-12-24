"""The hairline that separates one thing from the next."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QSize
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of


class Rule(QWidget):
    """``edge`` begins or ends a list, ``row`` stands between its rows."""

    def __init__(self, kind: Literal["edge", "row"] = "row") -> None:
        super().__init__()
        self._kind = kind

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1, 1)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = palette_of(self)
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), palette.rule if self._kind == "edge" else palette.rule_2)
