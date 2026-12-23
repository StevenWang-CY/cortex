"""In place of something that is not here: why, and what to press about it."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.views.days.saying import Why
from cortex.apps.desktop_shell.views.keyboard import hand_on


class Missing(StateView):
    """While somebody waits, a button that was pressed keeps its place, and the keyboard."""

    def __init__(self, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__("")
        self._then = then
        self.hide()

    def say(self, why: Why) -> None:
        act = self.button.words if why.waits else why.act
        if not act:
            hand_on(self.button, self._then)
        self.button.set_busy(why.waits)
        self.tell(why.title, why.detail, act)
        present(self, bool(why.title))


__all__ = ["Missing"]
