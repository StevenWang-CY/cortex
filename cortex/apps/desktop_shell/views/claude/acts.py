"""What can be pressed under a request at each moment of its life, and for how long."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WAITS, WIDEST


class Acts(QWidget):
    """One main button and the way out. They stay where they are while the page scrolls.

    What sends something is a button of its own. It is never another one with new words.
    """

    def __init__(self, page: Page, *, in_a_window: bool) -> None:
        """``page`` stands above it. A window of its own can be closed at any time, but there is no
        way back to another page while something is being sent."""

        super().__init__()
        self._in_a_window = in_a_window
        self.setMaximumWidth(WIDEST)
        self.send = Button("", "main")
        self.again = Button("", "main")
        self.leave = Button("Close" if in_a_window else "Back")
        self.note = LiveText("", "body", "ink_3")
        line = Bar()
        for part in (self.send, self.again, self.leave):
            line.put(part)
        line.put(self.note, far=True)
        column = Column(self, side=SIDE, bottom=BLOCK)
        column.put(Edge(page))
        column.put(line, SNUG)

    def tell(self, asking: Asking, *, long: bool) -> None:
        """Bring it in line. ``long``: somebody has begun to notice that they wait."""

        view, waits = asking.view, asking.waits
        going = waits == "to send" or (view is not None and view.phase == "sending")
        send, again = (view.send, view.again) if view is not None else ("", "")
        # First: whoever is at a button that goes comes to this one.
        self.leave.setEnabled(self._in_a_window or not going)
        if send:
            self.send.setText(send)
        self.send.set_busy(
            going or (waits == "to read" and long),
            "Sending it…" if going and not asking.example else WAITS,
        )
        self._have(self.send, bool(send) or going)
        if again:
            self.again.setText(again)
        self.again.set_busy(waits == "to read", WAITS)
        self._have(self.again, bool(again))
        self.note.tell(view.note if view is not None else "")

    def _have(self, button: Button, there: bool) -> None:
        """Whoever has pressed one that goes is then at the one that sends nothing."""

        if not there:
            hand_on(button, self.leave)
        present(button, there)


__all__ = ["Acts"]
