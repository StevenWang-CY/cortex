"""What everything that can be pressed has in common."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QAbstractButton

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import focus


class Pressable(QAbstractButton):
    """A real button underneath, so macOS reads it out as one.

    Tab always reaches it, Space and Return press it, and the ring appears only
    for those who came by keyboard. The arrow stays an arrow over it: on a Mac
    the hand is for a link.
    """

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.setText(text)
        # Left alone, it does what the system does with buttons, and Tab passes them on a Mac.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    @property
    def words(self) -> str:
        """What it says."""

        return self.text().replace("&&", "&")

    def setText(self, text: str) -> None:  # noqa: N802
        # Qt takes a single "&" for a shortcut and swallows it.
        text = text.replace("&", "&&")
        if text != self.text():
            super().setText(text)

    @property
    def hovered(self) -> bool:
        return self.isEnabled() and self.underMouse()

    @called_by_qt
    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        focus.arrived(self, event)

    @called_by_qt
    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        focus.left(self, event)

    @called_by_qt
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        focus.ring_of(self).leave()
        super().mousePressEvent(event)

    @called_by_qt
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """The second half of a double click presses nothing.

        The first half has done its work, and by now another button may stand here: the answer
        to a question that nobody has read yet.
        """

        event.accept()

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)
