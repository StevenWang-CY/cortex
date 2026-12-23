"""What the last weeks have in common: one sentence, and the one thing to do about it."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, HAIR, SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.keyboard import deafen, hand_on
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Finding, FindingAct

_NOT_TAKEN: Final = "Cortex has not taken this."


class FindingLine(QWidget):
    """The headline of the page while there is one, and below it what can be done.

    After a press it waits for a document in which something has changed. If none comes, it
    says so under what was pressed, which keeps its place.
    """

    pressed = Signal(object)
    """A ``FindingAct``."""

    def __init__(self, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__()
        self._then = then
        self._told: Finding | None = None
        self.title = Text("", "head")
        self.text = Text("", "body", "ink_2")
        self.trouble = LiveText("", "body", "ink", aloud=True)
        self.act, self.close_it = Button(""), Button("Got it")
        self._presses = QWidget()
        presses = Bar(self._presses)
        presses.put(self.act)
        presses.put(self.close_it)
        column = Column(self, side=GUTTER, top=BLOCK, bottom=SNUG)
        column.put(self.title)
        column.put(self.text, HAIR)
        column.put(self._presses, TIGHT)
        column.put(self.trouble, HAIR)

        self.act.clicked.connect(self._press)
        self.close_it.clicked.connect(self._close)
        self._answer = Waiting(self)
        self._answer.lost.connect(self._lose)
        self.hide()

    def tell(self, finding: Finding | None, *, there: bool = True) -> None:
        """What there is to say now. ``there``: Cortex runs, and would hear a press."""

        if finding is None:
            hand_on(self, self._then)
        elif not there:
            hand_on(self._presses, self._then)
        present(self._presses, there)
        if not there:
            self._rest()
        if finding == self._told:
            return
        self._told = finding
        self._rest()
        if finding is not None:
            self.title.setText(finding.title)
            self.text.setText(finding.text)
            self.act.setText(finding.label if finding.act else "")
            deafen(self.act)
        present(self, finding is not None)

    def _press(self) -> None:
        if self._told is not None and self._told.act is not None:
            self.trouble.tell("")
            self._answer.begin()
            self._keep_still(True)
            self.pressed.emit(FindingAct(id=self._told.id, act=self._told.act))

    def _close(self) -> None:
        if self._told is not None:
            self.pressed.emit(FindingAct(id=self._told.id, act="close"))

    def _lose(self) -> None:
        self._keep_still(False)
        self.trouble.tell(_NOT_TAKEN)

    def _rest(self) -> None:
        """Nobody waits, and nothing has gone wrong."""

        self._answer.end()
        self._keep_still(False)
        self.trouble.tell("")

    def _keep_still(self, still: bool) -> None:
        for button in (self.act, self.close_it):
            button.set_busy(still)


__all__ = ["FindingLine"]
