"""The last thing on the page of a day: the way to be rid of it, and how that went."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import MEASURE, SNUG
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.ask import Erase
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.waiting import Waiting

_LOST_MS: Final = 60_000
"""Programs are asked as well, and each owner writes. After this long there will be no answer."""
_SILENCE: Final = "Cortex can’t tell if it is gone. Try again in a moment."


class EraseDay(QWidget):
    """What goes is said before anybody can press for it. What has come of it stands at the same place."""

    wanted = Signal()

    def __init__(self, *, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__()
        self.setMaximumWidth(MEASURE)
        self._then = then
        self._about = ""
        self.said = LiveText("", "body", "ink_2", aloud=True)
        self.ask = Erase("Erase this day", "Erase this day", [("Erase it", True)])
        column = Column(self)
        column.put(self.said)
        column.put(self.ask, SNUG)
        self._answer = Waiting(self, lost_ms=_LOST_MS)
        self._answer.lost.connect(lambda: self.hear(_SILENCE))
        self.ask.opened.connect(self._say_what_goes)
        self.ask.answered.connect(self._begin)
        self._show()

    @property
    def waits(self) -> bool:
        """Somebody has pressed, and nobody has said yet what came of it."""

        return self._answer.on

    def begin_anew(self) -> None:
        """Another day is open, or none. Whatever stands here was about the one before."""

        self._answer.end()
        self.ask.button.set_busy(False)
        self.offer("")
        self.said.tell("")
        self._show()

    def offer(self, about: str) -> None:
        """What goes with this day, in words. Nothing if there is nothing to erase, or nobody there who
        could do it."""

        self._about = about
        self.ask.explain(about)
        if self.ask.is_open:
            if about:
                self.said.tell(about)
            else:
                self.ask.close_question()
        self._show()

    def close_question(self) -> bool:
        """Says whether there was one."""

        was_open = self.ask.is_open
        self.ask.close_question()
        return was_open

    def hear(self, what: str) -> None:
        """How it went."""

        self._answer.end()
        self.ask.button.set_busy(False)
        self.said.tell(what)
        self._show()

    def _say_what_goes(self, asking: bool) -> None:
        self.said.tell(self._about if asking else "")
        self._show()

    def _begin(self) -> None:
        self.ask.button.set_busy(True, "Erasing it…")
        self._answer.begin()
        self.wanted.emit()

    def _show(self) -> None:
        there = bool(self._about) or self.waits
        if not there:
            hand_on(self.ask, self._then)
        present(self.ask, there)
        present(self, there or bool(self.said.text()))


__all__ = ["EraseDay"]
