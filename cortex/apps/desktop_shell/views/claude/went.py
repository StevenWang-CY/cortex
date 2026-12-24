"""What went to Claude in the last seven days, to be read afterwards."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.quoted import Quoted
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import Section
from cortex.libs.schemas.views import WentRow, WentView
from cortex.services.presentation.words import LOOKED_ON

AT_FIRST: Final = 5
"""So many rows, until somebody wants to see the others."""
_ABOUT: Final = (
    "Every word that went stays on this Mac for seven days, and so does what came back. To read it"
    " afterwards is less than to read it before it goes."
)
_NOTHING: Final = "Nothing went in the last seven days."
_SILENT: Final = "Cortex doesn’t say what went. Try again in a moment."


class WhatWent(Section):
    """``wanted`` asks Cortex, with ``True`` to have it forget everything first. It answers with
    ``apply``."""

    wanted = Signal(bool)

    def __init__(self) -> None:
        super().__init__("What went to Claude", _ABOUT)
        self.line = LiveText("", "body", "ink_3")
        self._list = QWidget()
        self._column = Column(self._list)
        self.rows: list[Entry] = []
        self.more = Button("")
        self.more.clicked.connect(self._show_all)
        self.forget = Ask(
            "Forget it", "Whether to forget what went to Claude", [("Forget all of it", True)], "Keep it",
            kind="stop",
        )
        self.forget.answered.connect(lambda _: self.wanted.emit(True))
        self._acts = QWidget()
        acts = Bar(self._acts)
        acts.put(self.more)
        acts.put(self.forget)
        self.add(self.line, gap=SNUG)
        self.add(self._list, gap=HAIR)
        self.add(self._acts, gap=SNUG)
        self._all = self._others = False
        self.apply(WentView())

    @property
    def is_empty(self) -> bool:
        return not self.rows

    def apply(self, went: WentView | None) -> None:
        """``None``: nobody has answered. What is known already stays."""

        if went is None:
            self.line.tell(_SILENT if self.is_empty else "")
            return
        known = {entry.row: entry for entry in self.rows}
        self.rows = [known.pop(row) if row in known else Entry(row) for row in went.rows]
        for gone in known.values():
            hand_on(gone, self.line)
            gone.hide()
            gone.deleteLater()
        self._column.set_parts(self.rows)
        self.line.tell(" ".join(LOOKED_ON) if went.withheld else "" if went.rows else _NOTHING)
        self._show()

    def apply_others(self, there: bool) -> None:
        """Others can see this screen, or cannot any more. What may stand here then only Cortex
        says, so it is asked anew."""

        if there is not self._others:
            self._others = there
            self.wanted.emit(False)

    def _show_all(self) -> None:
        self._all = True
        self._show()

    def _show(self) -> None:
        for at, entry in enumerate(self.rows):
            present(entry, self._all or at < AT_FIRST)
        hidden = 0 if self._all else max(0, len(self.rows) - AT_FIRST)
        self.more.setText(f"Show all {len(self.rows)}" if hidden else "")
        present(self.forget, bool(self.rows))
        present(self._list, bool(self.rows))


class Entry(QWidget):
    """One of them. Its words are set only once somebody wants to read them."""

    def __init__(self, row: WentRow) -> None:
        super().__init__()
        self.row = row
        self.open = Button("Read it")
        self.open.clicked.connect(self._turn)
        self._whole: Group | None = None
        self._column = Column(self)
        self._column.put(Row(row.title, f"{row.when}. {row.line}", self.open))

    def _turn(self) -> None:
        if self._whole is None:
            self._whole = _whole(self.row)
            self._column.put(self._whole)
            self._whole.show()
        else:
            present(self._whole, not self._whole.isVisibleTo(self))
        self.open.setText("Put it away" if self._whole.isVisibleTo(self) else "Read it")


def _whole(row: WentRow) -> Group:
    whole = Group(f"{row.title}, word for word")
    words = Quoted()
    words.quote(row.words)
    column = Column(whole, bottom=BLOCK)
    column.put(words)
    column.put(Text(row.came, "body", "ink_2"), SNUG)
    if row.reply:
        reply = Quoted()
        reply.quote(row.reply)
        column.put(reply, HAIR)
    return whole


__all__ = ["AT_FIRST", "Entry", "WhatWent"]
