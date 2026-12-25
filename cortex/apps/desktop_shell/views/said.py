"""Saying that a stretch of the day was different from how Cortex took it."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QResizeEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import NEVER
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.page import bring_into_view
from cortex.apps.desktop_shell.ui.text import LiveText, say
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Part, SaidAct

_HEARD: Final = {
    "not one thing": "Then it wasn’t.", "hard": "It was hard going.", "usual": "It was as usual.",
    "easy": "It was easy.",
}
_NOT_TAKEN: Final = "Cortex didn’t answer. Nothing has changed."


class HowItWas(Group):
    """A slip under the line of a day, for the stretch that somebody has pressed: what Cortex took
    it for, and what they can say to that. Then it says what was heard, with "Undo".

    ``said`` brings a ``SaidAct`` with exactly the hours that stand here, and the line that is told
    anew is the answer to it. It is put away by its last button, by another press on the same
    stretch or beside all of them, and as soon as nobody can see it. The page adds Escape, and
    whatever else somebody goes on to.
    """

    said = Signal(object)

    def __init__(self, line: DayLine) -> None:
        super().__init__("How it was")
        self._line = line
        self._part: Part | None = None
        self._moment = 0
        """In this stretch, and in none that would be meant before it."""
        self._asked: SaidAct | None = None
        """What they have said, and has no answer yet."""
        self._heard: SaidAct | None = None
        """What they have said, and Cortex has taken."""
        self._needs = 0
        """So wide is what was asked."""
        self._answer = Waiting(self)
        self._answer.lost.connect(self._lose)

        self.sentence = LiveText("", "body", "ink")
        self.trouble = LiveText("", "body", "ink", aloud=True)
        self.answers = [Button(""), Button("")]
        self.undo, self.leave = Button(""), Button(NEVER)
        self._presses = Bar()
        for button in (*self.answers, self.undo, self.leave):
            self._presses.put(button)
        self._column = Column(self)
        self._column.put(self.sentence)
        self._column.put(self._presses, HAIR)
        self._column.put(self.trouble, HAIR)
        for index, button in enumerate(self.answers):
            button.clicked.connect(lambda _=False, at=index: self._say(at))
        self.undo.clicked.connect(self._take_back)
        self.leave.clicked.connect(self.close_it)
        line.pressed.connect(self._ask)
        line.passed.connect(self.close_it)
        line.changed.connect(self._hear)
        # Whoever came by mouse has the keyboard here, and Qt would hand it on to a button.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.hide()

    # -- opening it, and putting it away ------------------------------------

    def _ask(self, part: Part, moment: int) -> None:
        if part == self._part:
            self.close_it()
            return
        by_key = is_by_key(self.window().focusWidget())
        self._part, self._moment, self._heard = part, moment, None
        self._rest()
        self._draw()
        self._stand_under_it()
        present(self, True)
        self._turn_to(self.answers[0], by_key=by_key)
        self._come_into_view()

    def close_it(self) -> bool:
        """Says whether there was anything to put away."""

        if self._part is None:
            return False
        at = self.window().focusWidget()
        here, by_key = at is not None and (at is self or self.isAncestorOf(at)), is_by_key(at)
        self._part = self._heard = None
        self._rest()
        self._line.mean(None)
        stretch = self._line.stop_near(self._moment)
        if here:
            to = stretch if by_key and stretch is not None else self.window()
            give_keyboard(to, by_key=by_key)
            deafen(to)
        self.hide()
        return True

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            self.close_it()

    # -- saying something ---------------------------------------------------

    def _say(self, answer: int) -> None:
        if self._part is not None:
            part, word = self._part, self._part.words[answer].word
            self._send(SaidAct(word=word, start=part.start, end=part.end))

    def _take_back(self) -> None:
        if self._heard is not None:
            self._send(self._heard.model_copy(update={"take_back": True}))

    def _send(self, act: SaidAct) -> None:
        self.trouble.tell("")
        self._asked = act
        for button in (*self.answers, self.undo):
            button.set_busy(True)
        self._answer.begin()
        self.said.emit(act)

    def _hear(self) -> None:
        """The line says something else. What they have said is not offered there any more, and once
        it was taken back, it is again."""

        if self._part is not None and not self._line.parts:
            # Others look on, or nobody is there who would hear anything.
            self.close_it()
        act = self._asked
        if self._part is None or act is None:
            return
        meant = self._line.meant_at(self._moment)
        offered = meant is not None and any(word.word == act.word for word in meant.words)
        if offered is act.take_back:
            by_key = is_by_key(self.window().focusWidget())
            self._heard = None if act.take_back else act
            self._rest()
            self._draw()
            self._turn_to(self.answers[0] if act.take_back else self.undo, by_key=by_key)
            say(self.sentence, self.sentence.text())

    def _lose(self) -> None:
        self._rest()
        self.trouble.tell(_NOT_TAKEN)
        self._come_into_view()

    def _rest(self) -> None:
        """Nobody waits, and nothing has gone wrong."""

        self._asked = None
        self._answer.end()
        for button in (*self.answers, self.undo):
            button.set_busy(False)
        self.trouble.tell("")

    def _turn_to(self, button: Button, *, by_key: bool) -> None:
        """Whoever came by mouse has the slip itself, so that Space moves the page and says nothing."""

        give_keyboard(button if by_key else self, by_key=by_key)
        deafen(button)

    # -- drawing ------------------------------------------------------------

    def _come_into_view(self) -> None:
        """Once it has found its place, which may be below the edge of the page."""

        QTimer.singleShot(0, self, lambda: bring_into_view(self))

    def _draw(self) -> None:
        part, heard = self._part, self._heard
        if part is None:
            return
        self._line.mean(part)
        self.sentence.tell(part.said if heard is None else _HEARD[heard.word])
        self.setAccessibleName(self.sentence.text())
        labels = [word.label for word in part.words] if heard is None else []
        for index, button in enumerate(self.answers):
            button.setText(labels[index] if index < len(labels) else "")
        self.undo.setText("" if heard is None else "Undo")
        self.leave.setText(NEVER if heard is None else "Got it")

    def _stand_under_it(self) -> None:
        """The words begin with the stretch, or as far to the left of that as they need. There they
        stay: what is heard stands where it was said."""

        if self._part is None:
            return
        if self._heard is None:
            self._needs = max(self.sentence.sizeHint().width(), self._presses.sizeHint().width())
        for _, begin, _, _ in self._line.places([self._part]):
            left = max(GUTTER, min(round(begin), self._line.width() - GUTTER - self._needs))
            self._column.setContentsMargins(left, 0, GUTTER, SNUG)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._stand_under_it()


__all__ = ["HowItWas"]
