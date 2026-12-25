"""The first line. It is the goal, or asks for one, and this is where one writes it."""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QHideEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import NEVER, Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Entries, Item
from cortex.apps.desktop_shell.ui.typeset import natural_width
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.today.headline import Headline
from cortex.apps.desktop_shell.views.today.model import QUESTION
from cortex.apps.desktop_shell.views.waiting import Waiting

LONGEST: Final = 200
"""Letters in a goal, as in the browser."""
ABOVE: Final = 8
"""Kept free above the first line: a text cursor is higher than the line it stands in."""
_MOST: Final = 3
"""Goals from before, as in the browser. More of them would push the day out of the window."""
_OUTLINED: Final = 64
"""Letters of so many pixels of the screen, and larger ones, Qt draws from their outlines."""
_AN_ORDINARY_GOAL: Final = "write the section about tokens"
"""A line has room for that, or its letters are too large to write in."""


class _Writing(QWidget):
    """The line where the headline stood, and under it what one could also mean, and the three
    ways out: as everywhere. It is there only while somebody writes."""

    picked = Signal(str)
    done = Signal()
    """What is written is the goal."""
    left = Signal()
    """The goal is to stay as it is."""

    def __init__(
        self, words: str, role: Role, baseline: int, instead_of: str, others: Sequence[str], scale: float
    ) -> None:
        """``baseline`` is that of the headline's first line: the words stay on it, also in smaller
        letters. ``instead_of`` is the goal there is now, ``others`` there were before. ``scale``
        is how fine the screen is on which it will stand."""

        super().__init__()
        self.instead_of = instead_of
        self.field = Field(QUESTION, words, hint=QUESTION, role=role)
        self.line = self.field.line
        self.line.setMaxLength(LONGEST)
        if face(role).size * scale >= _OUTLINED:
            # Nothing thickens these letters, so they need not start out thinner.
            self.line.setFont(face(role).font)
        self._came = time.monotonic()
        self.line.installEventFilter(self)
        choices = [Item(goal, goal) for goal in others[:_MOST]]
        listed, rows = Group("Goals you had before"), Entries()
        rows.set_items(choices)
        rows.picked.connect(self.picked)
        Column(listed).put(rows)
        present(listed, bool(choices))
        ways = Bar()
        for button, wants in (
            (Button("Set the goal", "main"), self.done.emit), (Button("No goal"), lambda: self.picked.emit("")),
            (Button(NEVER), self.left.emit),
        ):  # fmt: skip
            button.clicked.connect(lambda _=False, wants=wants: wants())
            ways.put(button, far=button.words == NEVER)
            present(button, bool(instead_of) or button.words != "No goal")
        # What follows is as far away as from the headline, and some more.
        column = Column(self, bottom=SNUG)
        column.put(self.field, ABOVE + baseline - self.line.baseline)
        # The line one writes on lies over the first line of the list. What may stand between
        # them, that nobody has answered, keeps away from it.
        column.put(listed, -1)
        column.put(ways, SNUG)
        self.field.raise_()
        self.field.trouble.setContentsMargins(0, 0, 0, SNUG)

    @property
    def text(self) -> str:
        return " ".join(self.field.text.split())

    def mark_all(self) -> None:
        """From the end to the beginning: so the first words stay where they were."""

        self.line.setSelection(len(self.line.text()), -len(self.line.text()))

    @called_by_qt
    def eventFilter(self, _line: QObject, event: QEvent) -> bool:  # noqa: N802
        """The second half of a double click on the headline would mark one word of it here, and
        whoever writes then would write into the old goal."""

        just_came = time.monotonic() - self._came < Ask.JUST_NOW
        return just_came and event.type() is QEvent.Type.MouseButtonDblClick


class Goal(QWidget):
    """The headline, and in its place, once somebody presses it, a line to write another goal on.

    Return sets what is written, and so does going on to something else in this window, or
    closing it. Escape and "Never mind" leave the goal as it is. Whoever only looks around, with Tab or in
    another window, comes back to what they have written. Until Cortex has answered, the new
    goal stands here already. If no answer comes, the line is open again, with the words in it.
    """

    meant = Signal(str)
    """What the person works on from now on. Nothing at all is an answer too."""
    changed = Signal()
    """Somebody has begun or ended writing, or nobody has answered: the page is to be drawn
    anew, and says here again which goal is in force."""

    def __init__(self) -> None:
        super().__init__()
        self.headline = Headline()
        self.headline.clicked.connect(lambda: self.begin())
        self._goal = ""
        self._others: tuple[str, ...] = ()
        self._sent: str | None = None
        """What the person meant last, until something comes of it."""
        self._open: _Writing | None = None
        self._came_from: QWidget = self.headline
        self._by_key = False
        self._column = Column(self)
        self._column.put(self.headline, ABOVE)
        self._waiting = Waiting(self)
        self._waiting.lost.connect(self.changed)

    def tail(self, width: int) -> int:
        return self.headline.tail(width) if self._open is None else 0

    # -- what the page says -------------------------------------------------

    def tell(self, goal: str, others: tuple[str, ...]) -> None:
        """The goal that is in force, and others. Whoever is writing is not disturbed."""

        if goal != self._goal or goal == self._sent:
            self._sent = None
            self._waiting.end()
        self._goal, self._others = goal, others
        if self._sent is None:
            self.headline.show_goal(goal)
            if self._open is not None and self._open.field.trouble.text() and self._open.text == goal:
                # The answer has come after all.
                self.end()
        elif not self._waiting.on:
            self._ask_again(self._sent)

    @property
    def settled(self) -> bool:
        """The goal that stands here is the one that is in force."""

        return self._sent is None

    # -- writing ------------------------------------------------------------

    @property
    def field(self) -> Field | None:
        """The line, while somebody writes."""

        return self._open.field if self._open is not None else None

    @property
    def is_marked(self) -> bool:
        """The highlighter is here, over the words that the next letter replaces."""

        return self._open is not None and self._open.line.hasSelectedText()

    def begin(self, button: QWidget | None = None) -> None:
        """Somebody has pressed the headline, or a ``button`` elsewhere that is for this."""

        if self._open is not None:
            return
        self._came_from = button or self.headline
        self._by_key = is_by_key(self._came_from)
        opened = self._write(self.headline.goal, instead_of=self.headline.goal)
        give_keyboard(opened.line, by_key=self._by_key)
        if self._by_key:
            deafen(opened.line)
        opened.mark_all()
        self.headline.hide()
        self.changed.emit()

    def _ask_again(self, sent: str) -> None:
        """Nobody has answered. The words are still there, and what to do is up to the person."""

        self._sent = None
        opened = self._open
        if opened is None:
            opened = self._write(sent, instead_of=self._goal)
            self._came_from = self.headline
            at = self.window().focusWidget()
            if self.isVisible() and at in (None, self.window(), self.headline):
                opened.line.setFocus()
            self.headline.hide()
        self.headline.show_goal(self._goal)
        opened.instead_of = self._goal
        still = "The goal is still the old one." if self._goal else "The goal is not set."
        opened.field.refuse(f"Cortex didn’t answer. {still}")
        self.changed.emit()

    def _write(self, words: str, *, instead_of: str) -> _Writing:
        opened = _Writing(
            words, self._written_in(words), face(self.headline.role).baseline, instead_of,
            self._others, self.devicePixelRatioF(),
        )  # fmt: skip
        opened.picked.connect(self._say)
        opened.done.connect(self.finish)
        opened.left.connect(self.end)
        opened.line.returnPressed.connect(self.finish)
        opened.line.selectionChanged.connect(self.changed)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), opened, self.end)
        self._open = opened
        self._stand(opened, in_place_of=self.headline)
        return opened

    def _written_in(self, words: str) -> Role:
        """One writes on one line. So these are letters in which all of a goal can be read on it."""

        widest = max(natural_width(goal, face("lead")) for goal in (words, _AN_ORDINARY_GOAL))
        return "lead" if widest <= self.width() else "title"

    def _stand(self, part: QWidget, *, in_place_of: QWidget) -> None:
        """Only one of the two ever has a place. With both, everything below would be drawn once
        where it does not stay."""

        self._column.removeWidget(in_place_of)
        self._column.put(part, ABOVE if part is self.headline else 0)
        part.show()

    def end(self) -> None:
        """Back to where somebody came from, whatever is written."""

        self._close(self._came_from)

    def _close(self, back_to: QWidget) -> None:
        opened, self._open = self._open, None
        if opened is None:
            return
        window = self.window()
        at = window.focusWidget()
        was_here = at is not None and opened.isAncestorOf(at)
        if was_here:
            window.setFocus()
        self._stand(self.headline, in_place_of=opened)
        opened.hide()
        opened.deleteLater()
        self.changed.emit()
        if was_here:
            # Whoever came by mouse has the window itself, as when it opens.
            to = back_to if self._by_key and back_to.isVisibleTo(window) else window
            give_keyboard(to, by_key=self._by_key)
            deafen(to)

    def finish(self) -> None:
        """Somebody is done, or has gone on to something else in this window."""

        if self._open is None or self._open.text == self._open.instead_of:
            self.end()
        else:
            self._say(self._open.text)

    def _say(self, goal: str) -> None:
        is_new = goal != self.headline.goal
        if is_new:
            # First of all: where there was no goal, the headline is on the page from now on.
            self._sent = goal
            self._waiting.begin()
            self.headline.show_goal(goal)
        self._close(self.headline)
        if is_new:
            self.meant.emit(goal)

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        if not event.spontaneous():
            self.finish()
        super().hideEvent(event)


__all__ = ["ABOVE", "LONGEST", "Goal"]
