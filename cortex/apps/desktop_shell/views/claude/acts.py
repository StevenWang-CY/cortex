"""What can be pressed under a request at each moment of its life, and for how long."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.claude.asking import Asking, Phase
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.keyboard import deafen, hand_on
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST

_BACK: Final[dict[Phase, str]] = {"choosing": "Back", "answered": "Done"}
"""One step back. From wherever there are words to be read it leads to what may go along."""


class Acts(QWidget):
    """One main button and the way back. They stay where they are while the page scrolls.

    What would send something is a button of its own. It is never another one with new words.
    """

    def __init__(self, pages: Sequence[Page]) -> None:
        """``pages`` are those that stand above it, one at a time."""

        super().__init__()
        self.setMaximumWidth(WIDEST)
        self.show_it = Button("", "main")
        self.send = Button("Send it once", "main")
        self.back = Button("")
        self.note = LiveText("", "body", "ink_3", aloud=True)
        self.why_not = LiveText("", "body", "ink", aloud=True)
        self._edges = {page: Edge(page) for page in pages}
        line = Bar()
        for part in (self.show_it, self.send, self.back):
            line.put(part)
        line.put(self.note, far=True)
        column = Column(self, side=SIDE, bottom=BLOCK)
        for edge in self._edges.values():
            column.put(edge)
        column.put(self.why_not, SNUG)
        column.put(line, SNUG)

    def tell(self, asking: Asking, under: Page) -> None:
        """Bring it in line. ``under`` which of the pages it stands now."""

        phase, trouble = asking.phase, asking.trouble
        afresh = phase == "over" or (phase == "failed" and trouble is not None and trouble.again)
        if phase != "preparing":
            self.show_it.setText("Show it anew" if afresh else "Show me the request")
            self._name_the_way_back(_BACK.get(phase, "Change what goes"))
        self.back.setEnabled(phase != "sending")
        self.show_it.set_busy(phase == "preparing", "One moment…")
        self.show_it.setEnabled(not asking.choice.is_empty)
        self.send.set_busy(phase == "sending", "Sending it…")
        self._have(self.send, phase in ("reading", "sending"))
        self._have(self.show_it, afresh or phase in ("choosing", "preparing"))
        self.why_not.tell(asking.why_not)
        for page, edge in self._edges.items():
            present(edge, page is under)

    def _have(self, button: Button, there: bool) -> None:
        """Whoever has pressed one that goes is then at the one that sends nothing."""

        if not there:
            hand_on(button, self.back)
        present(button, there)

    def _name_the_way_back(self, words: str) -> None:
        if self.back.words != words:
            self.back.setText(words)
            deafen(self.back)


__all__ = ["Acts"]
