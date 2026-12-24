"""One line in the page that says what happened and what to press."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.arrange import Beside, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import Text, say


class Notice(QWidget):
    """It has a place in the page, between two hairlines, and covers nothing."""

    acted = Signal()

    def __init__(self, acts: QWidget | None = None) -> None:
        """``acts`` stands in place of the button, where there may be more to press than one."""

        super().__init__()
        self.text = Text("", "body", "ink")
        self.button = Button("")
        self.button.clicked.connect(self.acted)
        Beside(self, self.text, acts or self.button).setContentsMargins(0, 6, 0, 6)
        self._over = QTimer(self)
        self._over.timeout.connect(self.clear)
        self.hide()

    def tell(self, text: str, act: str = "", *, for_ms: int = 0) -> None:
        """Say it, with a button if there is something to press. 0: until it is cleared.

        What is up already is not read out once more.
        """

        news = not self.isVisible() or (text, act) != (self.text.text(), self.button.words)
        self.text.setText(text)
        self.button.setText(act)
        present(self, True)
        if news and self.isVisible():
            say(self.text, text)
        if for_ms:
            self._over.start(for_ms)
        else:
            self._over.stop()

    def clear(self) -> None:
        self._over.stop()
        self.hide()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = palette_of(self)
        with QPainter(self) as painter:
            painter.fillRect(0, 0, self.width(), 1, palette.rule)
            painter.fillRect(0, self.height() - 1, self.width(), 1, palette.rule)
