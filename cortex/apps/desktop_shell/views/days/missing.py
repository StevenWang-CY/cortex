"""In place of something that is not here: why, and what to press about it."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.views.days.saying import Why
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.remedies import Remedies


class Missing(StateView):
    """While somebody waits, a button that was pressed keeps its place, and the keyboard."""

    remedy_wanted = Signal(str)

    def __init__(self, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__("", kind="main")
        self._then = then
        self.remedies = Remedies(main=True)
        self.remedies.wanted.connect(self.remedy_wanted)
        layout = self.layout()
        assert isinstance(layout, Column)
        layout.put(self.remedies, SNUG)
        self.hide()

    def say(self, why: Why) -> None:
        act = self.button.words if why.waits else why.act
        if not act:
            hand_on(self.button, self._then)
        if not why.remedies:
            hand_on(self.remedies, self._then)
        self.button.set_busy(why.waits)
        self.tell(why.title, why.detail, act)
        self.remedies.offer(why.remedies)
        present(self, bool(why.title))


__all__ = ["Missing"]
