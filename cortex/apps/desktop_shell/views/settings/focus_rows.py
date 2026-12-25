"""The rows of "Focus and strain", besides the switches: who is silent, and how it was."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import WAITS, Section, Told, on_off
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import HowRow, LearnedView, SaidAct

_ASKS: Final = "How was the last half hour?"
_ASKS_HOW: Final = (
    "A small window asks it at most five times a day, when your hands rest, and goes by itself."
)


class Silent(Row):
    """A browser or an editor does not say what is in it, and here is what helps."""

    def __init__(self) -> None:
        self.connect_it = Button("")
        super().__init__("", "", self.connect_it)

    def tell_which(self, silent: str, connect: str) -> None:
        self.title.setText(silent)
        self.connect_it.setText(connect)
        self.connect_it.set_about(silent)


class How(Told):
    """How the last half hour was: one of three words, and the way to take it back."""

    said = Signal(object)
    """A ``SaidAct``. The document that follows from it is the answer."""

    def __init__(self) -> None:
        presses, bar = Group(_ASKS), Bar()
        presses.setLayout(bar)
        self.answers = [Button(""), Button(""), Button("")]
        self.take_back = Button("")
        for button in (*self.answers, self.take_back):
            bar.put(button)
        super().__init__(_ASKS, "", presses)
        for index, button in enumerate(self.answers):
            button.clicked.connect(lambda _=False, at=index: self._say(at))
        self.take_back.clicked.connect(self._take_back)
        self._row: HowRow | None = None
        self._answer = Waiting(self)
        self._answer.lost.connect(self._lose)

    def tell_how(self, row: HowRow | None) -> None:
        if row is None or row == self._row:
            return
        answered, self._row = self._answer.on, row
        by_key = is_by_key(self.window().focusWidget())
        had_it = any(button.hasFocus() for button in (*self.answers, self.take_back))
        self._rest()
        self.set_help(row.text)
        labels = [word.label for word in row.answers]
        for index, button in enumerate(self.answers):
            button.setText(labels[index] if index < len(labels) else "")
            button.set_about(_ASKS)
        self.take_back.setText(row.said.label if row.said is not None else "")
        if had_it:
            # What was pressed is gone, and what stands there now means something else.
            to = self.take_back if row.said is not None else self.answers[0]
            give_keyboard(to, by_key=by_key)
            deafen(to)
        if answered:
            say(self.help, row.text)

    def _say(self, answer: int) -> None:
        if self._row is not None:
            self._send(self.answers[answer], SaidAct(word=self._row.answers[answer].word))

    def _take_back(self) -> None:
        if self._row is not None and self._row.said is not None:
            self._send(self.take_back, SaidAct(word=self._row.said.word, take_back=True))

    def _send(self, pressed: Button, act: SaidAct) -> None:
        self.tell("")
        for button in (*self.answers, self.take_back):
            button.set_busy(True, WAITS if button is pressed else "")
        self._answer.begin()
        self.said.emit(act)

    def _rest(self) -> None:
        self._answer.end()
        for button in (*self.answers, self.take_back):
            button.set_busy(False)
        self.tell("")

    def _lose(self) -> None:
        self._rest()
        self.tell(as_said(NOT_TAKEN))


class Learned(Section):
    """What can be told from their answers, and whether they want to be asked."""

    def __init__(self, store: Store) -> None:
        super().__init__("What it learns from you")
        self.ask = on_off(store, "ask_how_it_was", "Ask me how it was", _ASKS_HOW)
        self.add(self.ask, gap=SNUG)

    def tell(self, view: LearnedView | None) -> None:
        if view is not None:
            self.about.setText(f"{view.title} {view.text}")


__all__ = ["How", "Learned", "Silent"]
