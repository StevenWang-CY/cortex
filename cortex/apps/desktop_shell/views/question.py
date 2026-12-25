"""The small window that asks how the last half hour was. One press, and it is gone."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QCursor

from cortex.apps.desktop_shell.theme.metrics import SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import Text, say
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.sheet import SheetOverOthers
from cortex.libs.schemas.views import QuestionView, SaidAct

_NOT_NOW: Final = "Not now"
_LOOK_AGAIN_MS: Final = 2_000
"""Whoever has the pointer on it may be about to press something. So it is looked at again so often,"""
_HELD_MS: Final = 60_000
"""and after so long it goes all the same."""
_JUST_NOW_MS: Final = 700
"""A click that comes so soon was meant for the window behind it."""


class QuestionSheet(SheetOverOthers):
    """It comes by itself, takes no keyboard, and goes by itself when its time is over.

    ``said`` brings a ``SaidAct`` with the half hour that it is about. Its owner calls ``apply`` for
    every document, ``forget`` when Cortex is gone, and ``hide_words`` while others can see the screen.
    """

    said = Signal(object)

    def __init__(self, clock: Callable[[], int] = this_moment) -> None:
        super().__init__("Question")
        self._clock = clock
        self._view = QuestionView(rev=0, id="")
        self._hidden = False
        self._came = 0
        self.title, self.text = Text("", "title"), Text("", "body", "ink_2")
        self.answers = [Button(""), Button(""), Button("")]
        self.not_now = Button(_NOT_NOW)
        bar = Bar()
        for index, button in enumerate(self.answers):
            button.clicked.connect(lambda _=False, at=index: self._say(at))
            bar.put(button)
        bar.put(self.not_now, far=True)
        self.column.put(self.title)
        self.column.put(self.text, TIGHT)
        self.column.put(bar, SNUG)
        self.not_now.clicked.connect(self._put_away)
        self.escaped.connect(self._put_away)
        self._over = QTimer(self, singleShot=True)
        self._over.timeout.connect(self._look)

    @property
    def is_there(self) -> bool:
        """And not on its way out."""

        return self.isVisible() and not self._leaving

    # -- what the owner says -----------------------------------------------

    def apply(self, view: QuestionView) -> None:
        """An older one changes nothing."""

        if view.rev >= self._view.rev:
            self._view = view
            self._look()

    def forget(self) -> None:
        """Cortex is gone: nobody would hear the answer. The next question counts anew."""

        self._view = QuestionView(rev=0, id="")
        self._look()

    def hide_words(self, hidden: bool) -> None:
        if hidden != self._hidden:
            self._hidden = hidden
            self._look()

    # -- coming and going --------------------------------------------------

    def _look(self) -> None:
        """Be there or not, as things stand now."""

        view, now = self._view, self._clock()
        rest = (view.ends or 0) - now
        held = rest > -_HELD_MS and self.is_there and self.geometry().contains(QCursor.pos())
        if view.id and not self._hidden and (rest > 0 or held):
            if not self.is_there:
                self._came = now
                self._draw(view)
                self.appear()
                say(self.title, f"{view.title} {', '.join(word.label for word in view.answers)}.")
            self._over.start(rest if rest > 0 else _LOOK_AGAIN_MS)
            return
        self._over.stop()
        if self.is_there:
            self.leave()

    def _draw(self, view: QuestionView) -> None:
        self.title.setText(view.title)
        self.text.setText(view.text)
        for index, button in enumerate(self.answers):
            button.setText(view.answers[index].label if index < len(view.answers) else "")
            button.set_about(view.title)

    # -- pressing ----------------------------------------------------------

    def _say(self, answer: int) -> None:
        view = self._view
        if not 0 <= self._clock() - self._came < _JUST_NOW_MS and self.is_there:
            self._put_away()
            self.said.emit(SaidAct(word=view.answers[answer].word, start=view.start, end=view.end))

    def _put_away(self) -> None:
        self._view = QuestionView(rev=self._view.rev, id="")
        self._look()


__all__ = ["QuestionSheet"]
