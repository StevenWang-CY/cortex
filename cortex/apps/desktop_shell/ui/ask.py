"""A button that asks one question."""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import replace
from typing import ClassVar, Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.button import Button, ButtonKind
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.page import bring_into_view

Answer = tuple[str, object]
NEVER: Final = "Never mind"
"""The way out of every question."""
_HOLDS: Final = replace(face("press"), weight=600)


class Ask(QWidget):
    """The answers are buttons too, so choosing is doing.

    There is nothing to confirm, because every answer can be taken back with
    one press. Where one cannot, the kind is ``stop``: the answers are in its
    colour, each says what it does, and the keyboard waits at the way out. The
    button that asks is plain, because it does nothing yet.

    An open question takes the width there is, and as many lines as its answers
    need. ``opened`` tells the view, if it has to make room.

    ``holds`` is the answer that is true already, if there is one. It is shown as the
    place is that somebody is at, by ink and weight, and the keyboard begins there. One that
    is not among the answers stands before them.

    One that ``stays`` is there, and deaf, until its owner calls ``close_question``: what comes of
    the answer takes its place, and nothing else does in between.
    """

    JUST_NOW: ClassVar[float] = 0.4
    """For so many seconds a question that has just come takes no answer, only the way out.
    The keyboard is at the first answer, and somebody who presses Return twice would give it
    before they have read the question."""

    answered = Signal(object)
    opened = Signal(bool)

    def __init__(
        self, label: str, question: str, answers: Sequence[Answer], *, kind: ButtonKind = "plain",
        stays: bool = False,
    ) -> None:
        """``question`` is for those who listen."""

        super().__init__()
        self.button = Button(label, "plain" if kind == "stop" else kind)
        self.holds: Answer | None = None
        self._question = question
        self._stays = stays
        self._kind: ButtonKind = "stop" if kind == "stop" else "plain"
        self._answers = tuple(answers)
        self._given = self._answers
        """What the open question can be answered with."""
        self._open: _Answers | None = None
        self._came = 0.0
        self._column = Column(self)
        self._column.put(self.button)
        self.button.clicked.connect(self.open)
        self.setFocusProxy(self.button)

    @property
    def baseline(self) -> int:
        return self.button.baseline

    @property
    def is_open(self) -> bool:
        return self._open is not None

    @property
    def choices(self) -> list[Button]:
        """The buttons of the open question, the way out last."""

        return [] if self._open is None else self._open.buttons

    def open(self) -> None:
        if self._open is not None:
            return
        by_key = focus.ring_of(self.button).around is self.button
        self._given, now = _with(self.holds, self._answers)
        texts = [text for text, _ in self._given]
        self._open = _Answers(self._question, texts, self._kind, now)
        self._open.chosen.connect(self._choose)
        self._came = time.monotonic()
        self._column.put(self._open)
        self._open.show()
        # A quick Return must not be the one that destroys something.
        at = self._open.buttons[-1 if self._kind == "stop" else now or 0]
        self.setFocusProxy(at)
        at.setFocus(Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.OtherFocusReason)
        self.button.hide()
        self.opened.emit(True)
        # Once the answers have found their place, which may be below the edge of the page.
        QTimer.singleShot(0, self, lambda: bring_into_view(self))

    def close_question(self) -> None:
        """Back to the button, with the keyboard where it was."""

        answers, self._open = self._open, None
        if answers is None:
            return
        # Asked of the window: a part names the last child that ever had the keyboard.
        at = self.window().focusWidget()
        within = at is not None and answers.isAncestorOf(at)
        around = focus.ring_of(self.button).around
        by_key = around is not None and answers.isAncestorOf(around)
        self.button.show()
        self.setFocusProxy(self.button)
        if within:
            self.button.setFocus(
                Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.OtherFocusReason
            )
        answers.hide()
        self._column.removeWidget(answers)
        answers.deleteLater()
        self.opened.emit(False)

    def _choose(self, index: int) -> None:
        is_an_answer = index < len(self._given)
        if is_an_answer and time.monotonic() - self._came < self.JUST_NOW:
            return
        if is_an_answer and self._stays:
            for button in self.choices:
                button.set_busy(True)
        else:
            self.close_question()
        if is_an_answer:
            self.answered.emit(self._given[index][1])

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self._open is not None:
            self.close_question()
            return
        super().keyPressEvent(event)


class Erase(Ask):
    """For what is gone afterwards. The first answer stands where this button stood, and nobody can take
    it back, so the question takes none for a whole second."""

    JUST_NOW: ClassVar[float] = 1.0

    def __init__(self, label: str, question: str, answers: Sequence[Answer], help: str = "") -> None:
        super().__init__(label, question, answers, kind="stop")
        self.explain(help)

    def explain(self, help: str) -> None:
        """What goes. Help is read out after the name. A description macOS may read in its place."""

        self.button.setWhatsThis(help)


def _with(holds: Answer | None, answers: tuple[Answer, ...]) -> tuple[tuple[Answer, ...], int | None]:
    """All that can be chosen, and which of it is so already."""

    if holds is None:
        return answers, None
    now = next((index for index, (_, value) in enumerate(answers) if value == holds[1]), None)
    return (answers, now) if now is not None else ((holds, *answers), 0)


class _Answers(Group):
    chosen = Signal(int)

    def __init__(
        self, question: str, answers: Sequence[str], kind: ButtonKind, now: int | None
    ) -> None:
        super().__init__(question)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.buttons = [
            _Now(text) if index == now else Button(text, kind) for index, text in enumerate(answers)
        ]
        self.buttons.append(Button(NEVER))
        line = Bar(self, between=16)
        for index, button in enumerate(self.buttons):
            line.put(button, far=index == len(answers))
            button.clicked.connect(lambda _=False, at=index: self.chosen.emit(at))


class _Now(Button):
    """The answer that holds already."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._face = _HOLDS
        self.setAccessibleName(f"{text}, chosen")

    def _ground(self, painter: QPainter) -> QColor:
        super()._ground(painter)
        return palette_of(self).ink
