"""One line to type in, on a line."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import (
    QFocusEvent,
    QFontMetrics,
    QFontMetricsF,
    QInputMethodEvent,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import Role, face, for_typing
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, han_in, typeset

_Part = QInputMethodEvent.AttributeType


class Field(QWidget):
    """The line under it turns to ink while somebody types.

    What was typed counts when the person presses Return or goes elsewhere, and is
    in force unless the view says ``refuse``. Escape goes back to what is in force.
    """

    committed = Signal(str)

    def __init__(
        self, name: str, text: str = "", *, label: str = "", hint: str = "", role: Role = "body",
        secret: bool = False,
    ) -> None:
        """``name`` is for those who listen, ``label`` stands before the text, ``hint`` in it."""

        super().__init__()
        self._in_force = self._before = text
        self.line = _Line(text, role, secret=secret)
        self.line.setAccessibleName(name)
        self.line.setPlaceholderText(hint)
        self.trouble = LiveText("", "small", "ink_2", aloud=True)
        self._rule = _Underline(self.line)

        row = Bar(between=10)
        if label:
            before = Text(label, "small", "ink_3", most=1)
            before.setBuddy(self.line)
            row.put(before)
        row.put(self.line)
        column = Column(self)
        column.put(row)
        column.put(self._rule, 5)
        column.put(self.trouble, 5)
        self.setFocusProxy(self.line)

        self.line.textEdited.connect(lambda _: self._complain(""))
        self.line.editingFinished.connect(self.commit)

    @property
    def text(self) -> str:
        return self.line.text()

    # -- what the view says -------------------------------------------------

    def show_text(self, text: str) -> None:
        """What is in force. If that is news, it is shown, but not to whoever is typing."""

        if text == self._in_force:
            return
        typing = self.line.hasFocus() and self.text != self._in_force
        self._in_force = self._before = text
        if not typing:
            self._put_back()

    def refuse(self, why: str) -> None:
        """What was sent last is not in force. It stays, to be corrected or sent once more."""

        self._in_force = self._before
        self._complain(why)

    # -- what the person does -----------------------------------------------

    def commit(self) -> None:
        if self.text != self._in_force:
            self._before, self._in_force = self._in_force, self.text
            self._complain("")
            self.committed.emit(self.text)

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape takes back what is not in force. If there is no such thing, it is for the window."""

        if event.key() == Qt.Key.Key_Escape and self.text != self._in_force:
            self._put_back()
            return
        super().keyPressEvent(event)

    def _put_back(self) -> None:
        self.line.show_words(self._in_force)
        self._complain("")

    def _complain(self, why: str) -> None:
        self.trouble.tell(why)
        self.line.setWhatsThis(why)


class _Line(QLineEdit):
    """Qt's own text field without its frame, its ground and its margins.

    Qt draws it only while somebody types. At rest its words are set like all others:
    from the beginning, with three dots if there are more.
    """

    MARGIN: Final = 2
    """What Qt keeps free at both ends. The letters belong on the edge."""

    focus_changed = Signal()

    def __init__(self, text: str, role: Role, *, secret: bool) -> None:
        super().__init__()
        self._face = face(role)
        self._secret = secret
        self._changed = False
        if secret:
            self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setProperty("bare", True)
        self.setFont(for_typing(self._face))
        self._begin_on_the_edge()
        metrics = QFontMetricsF(self.font())
        self.setFixedHeight(math.ceil(metrics.ascent()) + math.ceil(metrics.descent()) + 2)
        self.textChanged.connect(self._change)
        self.show_words(text)

    @property
    def baseline(self) -> int:
        """Where Qt puts it: the font in the middle, half a pixel down."""

        metrics = QFontMetrics(self.font())
        return (self.height() - metrics.height() + 1) // 2 + metrics.ascent()

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(80, self.height())

    minimumSizeHint = sizeHint  # noqa: N815

    def show_words(self, text: str) -> None:
        self.setText(text)
        self._begin_at_the_beginning()

    def _change(self) -> None:
        self._changed = True
        self._begin_on_the_edge()
        self._tell_the_rest()

    def _begin_on_the_edge(self) -> None:
        """Where the same words begin that are only to be read."""

        first = typeset(self.text()[:1], self._face).pulled if self.text() and not self._secret else 0.0
        self.setTextMargins(-self.MARGIN - int(first), 0, -self.MARGIN, 0)

    # -- at rest ------------------------------------------------------------

    @property
    def _in_use(self) -> bool:
        """Also while another window is in front: nothing moves until the person is back."""

        return self.window().focusWidget() is self

    def _begin_at_the_beginning(self) -> None:
        """Qt scrolls to its cursor, and a click counts from where Qt has scrolled to."""

        if not self._in_use:
            self.setCursorPosition(0)

    def _at_rest(self) -> Block:
        return typeset(self.text() or self.placeholderText(), self._face, self.width(), most=1)

    def _tell_the_rest(self) -> None:
        if not self._secret:
            show_whole(self, self.text(), cut=self._at_rest().cut)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_the_rest()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._changed:
            self._set_han()
        # Always, because here Qt finds out how far it has scrolled.
        super().paintEvent(event)
        if self._in_use or self._secret:
            return
        palette = palette_of(self)
        ink = palette.ink if self.text() and self.isEnabled() else palette.ink_3
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), ground_of(self))
            self._at_rest().draw(painter, 0, self.baseline - self._face.baseline, ink)

    @called_by_qt
    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit()

    @called_by_qt
    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._begin_at_the_beginning()
        self.focus_changed.emit()

    # -- Chinese and Japanese -----------------------------------------------

    @called_by_qt
    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # noqa: N802
        super().inputMethodEvent(event)
        self._set_han(event.preeditString(), [
            part for part in event.attributes() if part.type is not _Part.Selection
        ])

    def _set_han(self, composing: str = "", looks: Sequence[QInputMethodEvent.Attribute] = ()) -> None:
        """Give these letters the face they have everywhere else.

        Qt would take them from a font of its own choice, larger and bolder than the
        words beside them. A text field has no styles, but what is being composed in it
        has, and Qt lets those lie anywhere in the line. So the last word of the input
        method is said once more, with our styles added.
        """

        self._changed = False
        if self._secret:
            return
        cursor, letters = self.cursorPosition(), self.text().encode("utf-16-le", "surrogatepass")
        before, after = letters[: 2 * cursor], letters[2 * cursor :]
        words = (before + composing.encode("utf-16-le") + after).decode("utf-16-le", "replace")
        styles = [
            QInputMethodEvent.Attribute(_Part.TextFormat, part.start - cursor, part.length, part.format)
            for part in han_in(words, self._face, typing=True)
        ]
        super().inputMethodEvent(QInputMethodEvent(composing, [*looks, *styles]))


class _Underline(QWidget):
    def __init__(self, line: _Line) -> None:
        super().__init__()
        self._line = line
        self.setFixedHeight(2)
        line.focus_changed.connect(self.update)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, typing = palette_of(self), self._line.hasFocus()
        with QPainter(self) as painter:
            painter.fillRect(
                0, 0, self.width(), 2 if typing else 1, palette.ink if typing else palette.lane
            )
