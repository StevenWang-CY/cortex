"""The last line of the list: the way to take the days along as a file, and how that went."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QStandardPaths, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFileDialog, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.waiting import Waiting

_KINDS: Final = (("For a spreadsheet, CSV", "csv"), ("For a program, JSON", "json"))
_LOST_MS: Final = 30_000
"""Reading three months takes longer than reading a day."""
_AGAIN: Final = "Try again"

Where = Callable[[QWidget, Path], str]
"""Asks where a file is to go, and proposes a place and a name. No answer if somebody thought
better of it."""


def ask_where(over: QWidget, proposed: Path) -> str:
    """The Mac's own question for a file."""

    kind = proposed.suffix.removeprefix(".")
    path, _ = QFileDialog.getSaveFileName(over, "Export", str(proposed), f"{kind.upper()} (*.{kind})")
    return path


class Foot(QWidget):
    """Asks for the kind of file, then where to, and then for the file itself."""

    wanted = Signal(str, str)
    """Where to, and "csv" or "json"."""

    def __init__(self, where: Where, *, then: QWidget) -> None:
        """``then`` has the keyboard once there is nothing to press here any more."""

        super().__init__()
        self._where = where
        self._then = then
        self._name = self._act = ""
        documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        self._folder = Path(documents)
        """Where the last file went. Without one macOS would propose the root of the disk."""
        self._file = ("", "")
        self.said = LiveText("", "body", "ink_2", aloud=True)
        self.again = Button("")
        self.export = Ask("Export", "Export what this Mac has kept", _KINDS)
        bar = Bar()
        bar.put(self.said)
        bar.put(self.again)
        bar.put(self.export, far=True)
        Column(self, side=GUTTER, top=SNUG, bottom=BLOCK).put(bar)

        self.export.opened.connect(lambda asking: self._say("") if asking else None)
        self.export.answered.connect(self._ask_where)
        self.again.clicked.connect(self._try_again)
        self._answer = Waiting(self, lost_ms=_LOST_MS)
        self._answer.slow.connect(lambda: self._say("One moment.", self._act))
        # Whoever writes it may only be slow.
        self._answer.lost.connect(lambda: self._say("Cortex can’t tell if the file was written.", _AGAIN))
        self.offer("")

    def offer(self, name: str) -> None:
        """What the file is to be called. Nothing if there is nothing to take along, or nobody
        there who could hand it out."""

        self._name = name
        if not name:
            self.export.close_question()
        self._show()

    def tell(self, text: str) -> None:
        """Something about one of the days, for whoever is back at all of them."""

        if not self._answer.on:
            self._say(text)

    def hear(self, path: str, trouble: str, incomplete: bool = False) -> None:
        """The file is there, or it is not. ``trouble`` is a sentence for the person. Whatever
        is not about the last file comes too late."""

        if path != self._file[0]:
            return
        self._answer.end()
        if trouble:
            self._say(f"Nothing was saved. {trouble}", _AGAIN)
        else:
            lacks = " Some of it couldn’t be read and is missing." if incomplete else ""
            self._say(f"Saved as {Path(path).name}.{lacks}")

    def _ask_where(self, kind: str) -> None:
        path = self._where(self, self._folder / f"{self._name}.{kind}")
        if path:
            self._folder, self._file = Path(path).parent, (path, kind)
            self._write()

    def _write(self) -> None:
        self._answer.begin()
        self.wanted.emit(*self._file)

    def _try_again(self) -> None:
        self._write()
        self._answer.notice()

    # -- what there is to see -----------------------------------------------

    def _say(self, text: str, act: str = "") -> None:
        self.said.tell(text)
        self._act = act
        self._show()

    def _show(self) -> None:
        act = self._act if self._name else ""
        if not self._name:
            hand_on(self, self._then)
        elif not act:
            hand_on(self.again, self.export)
        # Pressed, it keeps its place until something has come of it.
        self.again.set_busy(self._answer.on)
        self.again.setText(act)
        present(self.export, bool(self._name))
        present(self, bool(self._name or self.said.text()))

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """What was said about a file is over with the visit."""

        super().hideEvent(event)
        if not event.spontaneous():
            self.export.close_question()
            if not self._answer.on:
                self._say("")


__all__ = ["Foot", "Where", "ask_where"]
