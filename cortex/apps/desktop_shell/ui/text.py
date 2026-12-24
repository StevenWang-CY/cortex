"""Words, and words that change."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import QLabel, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import MARK_RADIUS
from cortex.apps.desktop_shell.theme.palette import Ink, palette_of
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, typeset

_EVEN: Final = {"lead", "title"}


class Text(QLabel):
    """Words in one of the roles, at the left or, if so aligned, at the right. Never centred.

    A label underneath, because macOS reads out labels and passes over plain
    widgets; only the drawing is ours. Without words it is not there: it takes no
    room, and neither does the gap before it.
    """

    def __init__(
        self, text: str = "", role: Role = "body", ink: Ink = "ink", *, most: int = 0
    ) -> None:
        """``most`` lines, then three dots; 0 is as many as it takes."""

        super().__init__()
        self._face = face(role)
        self._ink: Ink = ink
        self._most = most
        self._even = role in _EVEN
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        if not text or not self.text():
            present(self, bool(text))
        if text != self.text():
            super().setText(text)
            self._tell_the_rest()

    @property
    def block(self) -> Block:
        """The words as they are drawn at the present width."""

        return self._set(self.width())

    @property
    def baseline(self) -> int:
        """Of the first line, for what stands beside the words."""

        return self.contentsMargins().top() + self._face.baseline

    def tail(self, width: int) -> int:
        """How far letters hang below the last line, for what stands under the words."""

        return self._set(width).tail

    def _set(self, width: int) -> Block:
        room = width - self._margins().width()
        return typeset(self.text(), self._face, room, most=self._most, even=self._even)

    def _margins(self) -> QSize:
        margins = self.contentsMargins()
        return QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _tell_the_rest(self) -> None:
        if self._most:
            show_whole(self, self.text(), cut=self.block.cut)

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        block = self._set(width)
        return block.height + block.tail + self._margins().height()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        whole = typeset(self.text(), self._face, most=self._most)
        return QSize(int(whole.width + whole.pulled) + 1, whole.height + whole.tail) + self._margins()

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        least = 4 * self._face.size + self._margins().width()
        return QSize(min(self.sizeHint().width(), least), self._face.line + self._margins().height())

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_the_rest()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        room, block = self.contentsRect(), self.block
        to_the_right = bool(self.alignment() & Qt.AlignmentFlag.AlignRight)
        x = room.left() + (room.width() - block.width if to_the_right else 0)
        with QPainter(self) as painter:
            block.draw(painter, x, room.top(), palette_of(self).of(self._ink))


class Marked(Text):
    """Words under the highlighter: this is now, or this is here. One in a view at the most."""

    def __init__(self, text: str) -> None:
        super().__init__(text, "label", "on_mark", most=1)
        self.setContentsMargins(6, 1, 6, 1)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette_of(self).mark)
            painter.drawRoundedRect(QRectF(self.rect()), MARK_RADIUS, MARK_RADIUS)
        super().paintEvent(event)


class LiveText(Text):
    """Words that change while somebody looks on: a time, a note, a result.

    Told the same again, it does nothing.
    """

    def __init__(
        self, text: str = "", role: Role = "body", ink: Ink = "ink", *, aloud: bool = False
    ) -> None:
        """``aloud`` has the system read a change to those who listen."""

        super().__init__(text, role, ink)
        self._aloud = aloud

    def tell(self, text: str, spoken: str = "") -> bool:
        """Show ``text``. ``spoken`` stands in for figures that do not read well aloud."""

        if text == self.text() and spoken == self.accessibleName():
            return False
        self.setText(text)
        self.setAccessibleName(spoken)
        if self._aloud and self.isVisible():
            say(self, spoken or text)
        return True


def say(widget: QWidget, text: str) -> None:
    """Have the system read ``text`` out when it is done with what it is reading."""

    if text and QAccessible.isActive():
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(widget, text))
