"""About what Cortex says nothing for a while, because nobody took it up, and how it speaks again."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import Reason
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Silence


class Silenced(QWidget):
    """Stands in the row of what it is about. The control there stays as it was: nobody has switched
    anything off.

    ``again`` tells that the button was pressed. The answer is a document without this silence.
    """

    again = Signal()

    def __init__(self, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__()
        self._then = then
        self._silence: Silence | None = None
        self.line = LiveText("", "body", "ink")
        self.button = Button("")
        self.why = Reason()
        said, column = Bar(), Column(self)
        said.put(self.line)
        said.put(self.button)
        column.put(said)
        column.put(self.why, HAIR)
        self._answer = Waiting(self)
        self._answer.lost.connect(self._lose)
        self.button.clicked.connect(self._press)
        self.hide()

    def tell(self, silence: Silence | None, about: str = "") -> None:
        """``about`` is the title of the row, for those who hear the button alone."""

        if silence == self._silence:
            return
        self._silence = silence
        self._rest()
        if silence is None:
            hand_on(self, self._then)
        else:
            self.line.tell(silence.line)
            self.button.setText(silence.label)
            self.button.set_about(about)
        present(self, silence is not None)

    def _press(self) -> None:
        self.why.give("")
        self.button.set_busy(True)
        self._answer.begin()
        self.again.emit()

    def _rest(self) -> None:
        self._answer.end()
        self.button.set_busy(False)
        self.why.give("")

    def _lose(self) -> None:
        self._rest()
        self.why.give(as_said(NOT_TAKEN))


__all__ = ["Silenced"]
