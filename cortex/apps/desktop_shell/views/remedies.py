"""What helps while Cortex is not there: the same buttons on every page, each time in its place."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Bar, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.now import QUIT, Remedy

SAYS: Final[Mapping[Remedy, str]] = MappingProxyType({
    "start": "Start Cortex", "again": "Try again", "replace": "Quit the other one",
    "newest": "Get the newest Cortex", "show": "Show in Finder", "anew": "Start with an empty one", "log": "Show the log",
    "quit": QUIT,
})
_REPAIR: Final = frozenset({"start", "again", "replace", "newest"})
"""After these all may be well again. The others lead somewhere."""


class Remedies(QWidget):
    """Beside one another. What puts a file aside asks first, and has the place for itself then."""

    wanted = Signal(str)
    """A ``Remedy``."""
    asks = Signal(bool)
    """A question is open, or closed again."""

    def __init__(self, *, main: bool = False) -> None:
        """``main``: this view is about Cortex not being there. So what repairs that is the main
        button of it."""

        super().__init__()
        self.offered: tuple[Remedy, ...] = ()
        self.empty = Ask(
            SAYS["anew"], "What becomes of the old one", [("Put the old one aside", "anew")]
        )
        self.empty.answered.connect(lambda name: self.wanted.emit(name))
        self.empty.opened.connect(self._make_room)
        self.parts: dict[Remedy, Button | Ask] = {"anew": self.empty}
        bar = Bar(self)
        for name, words in SAYS.items():
            if name not in self.parts:
                button = Button(words, "main" if main and name in _REPAIR else "plain")
                button.clicked.connect(lambda _=False, name=name: self.wanted.emit(name))
                self.parts[name] = button
            self.parts[name].hide()
            bar.put(self.parts[name])
        self.hide()

    def offer(self, remedies: tuple[Remedy, ...]) -> None:
        """These, and no others."""

        if remedies != self.offered:
            self.offered = remedies
            self.empty.close_question()
            for name, part in self.parts.items():
                present(part, name in remedies)
        present(self, bool(remedies))

    def _make_room(self, asking: bool) -> None:
        for name in self.offered:
            if name != "anew":
                present(self.parts[name], not asking)
        self.asks.emit(asking)


__all__ = ["SAYS", "Remedies"]
