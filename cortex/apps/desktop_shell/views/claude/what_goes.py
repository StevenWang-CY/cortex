"""What goes to Claude: with the code in sight or without, shown first or not, and what has gone."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.claude.model import ABOUT_CODE, CODE
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import Section, Told, on_off
from cortex.apps.desktop_shell.views.settings.store import Store, as_said
from cortex.libs.schemas.views import WentView

_ABOUT_AHEAD: Final = "Cortex asks Claude without showing you first. To agree, read an example."
_WENT: Final = "What went in the last seven days"
_SILENT: Final = "Cortex doesn’t say. Try again in a moment."


class WhatGoes(Section):
    """Of the two ways in which Claude is asked, the one that holds is marked. Whoever wants to know what
    Claude would get reads an example, so the button for that is always there. Back leads one press.
    """

    example_wanted = Signal()
    went_wanted = Signal()

    def __init__(self, store: Store) -> None:
        super().__init__("What goes to Claude")
        self._store = store
        self.code = on_off(store, "claude_code", CODE, ABOUT_CODE)
        self.back, self.example = Button("Show me again"), Button("Read an example")
        self.back.clicked.connect(lambda: store.change("claude_ahead", None))
        self.example.clicked.connect(self.example_wanted)
        self.shown = Told("Show me each request", "", self.back, marked="now")
        self.ahead = Told("Go ahead", _ABOUT_AHEAD, self.example, marked="now")
        self.read = Button("Read it")
        self.read.clicked.connect(self.went_wanted)
        self.went = Told(_WENT, "", self.read)
        # Without a key only the last of them is there, and it stands where the first one does.
        rows = QWidget()
        column = Column(rows)
        for row in (self.code, self.shown, self.ahead, self.went):
            column.put(row)
        self.add(rows, gap=HAIR)
        present(self.read, False)
        self.follow()

    def apply_went(self, went: WentView | None) -> None:
        """``None`` if nobody has said what went. What was known already stays."""

        self.went.tell(_SILENT if went is None and not self.read.isVisibleTo(self) else "", in_view=False)
        if went is None:
            return
        if not went.rows:
            hand_on(self.read, self.went.title)
        self.went.title.setText(_WENT if went.rows else went.title)
        present(self.read, bool(went.rows))

    def follow(self) -> None:
        """Bring it in line with what is chosen."""

        store = self._store
        ahead = store.now.claude_ahead is not None
        if not ahead:
            hand_on(self.back, self.example)
        present(self.back, ahead)
        for row, holds in ((self.shown, not ahead), (self.ahead, ahead)):
            assert row.mark is not None
            present(row.mark, holds)
        self.ahead.set_help(store.note("claude_ahead") if ahead else _ABOUT_AHEAD)
        why_not = "" if ahead else as_said(store.why_not("claude_ahead"))
        self.ahead.tell(why_not, in_view=store.was_refused("claude_ahead"))


__all__ = ["WhatGoes"]
