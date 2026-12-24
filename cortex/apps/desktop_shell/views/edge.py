"""The line under a page that goes on behind it."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.page import Page


class Edge(QWidget):
    """Stands between a page and what stays below it. Once the last words of the page are there it
    cannot be seen, and keeps its place all the same: nothing moves when it comes or goes."""

    def __init__(self, page: Page) -> None:
        super().__init__()
        self._bar = page.verticalScrollBar()
        self._empty = page.column.contentsMargins().bottom()
        """So much under the last words is nothing to scroll to."""
        self._cut = False
        self._bar.valueChanged.connect(self._look)
        self._bar.rangeChanged.connect(self._look)

    def _look(self, *_: int) -> None:
        cut = self._bar.value() < self._bar.maximum() - self._empty
        if cut != self._cut:
            self._cut = cut
            self.update()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1, 1)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._cut:
            with QPainter(self) as painter:
                painter.fillRect(self.rect(), palette_of(self).rule)


__all__ = ["Edge"]
