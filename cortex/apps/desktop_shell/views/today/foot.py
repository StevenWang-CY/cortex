"""The last lines of the page: what Cortex keeps to itself, and what there is to press."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

from PySide6.QtCore import Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import LiveText
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.remedies import SAYS, Remedies
from cortex.apps.desktop_shell.views.today.model import (
    END_OF_DAY,
    IN_VAIN,
    PAUSES,
    RESUME,
    UNTIL_I_SAY,
    Last,
    Press,
    Sight,
)
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import PauseAct

_ACTS: Final[Mapping[Press, PauseAct]] = MappingProxyType(
    {"resume": RESUME, "end": END_OF_DAY, "speak": RESUME}
)
_DOES: Final[Mapping[Press, str]] = MappingProxyType({"pause": "Pausing…"})
"""On a button that waits for its answer, if its own words would not say that."""


class Foot(QWidget):
    """What changes the day is answered by a document, and all of it is deaf until then. If there
    is no answer, that is said above the buttons, until something is pressed again or has changed.
    """

    paused = Signal(object)
    """A ``PauseAct``."""
    remedy_wanted = Signal(str)
    goal_wanted = Signal()
    """There is none, and somebody wants to write one."""
    company_wanted = Signal()
    """Somebody wants to connect a browser or an editor."""
    pressed = Signal()
    """One of the buttons, whatever comes of it: somebody has gone on from the page above."""

    def __init__(self) -> None:
        super().__init__()
        self.said = LiveText("", "body", "ink_2", aloud=True)
        self.quiet = LiveText("", "body", "ink_2")
        self.speak = Button("Speak again")
        self.company = Button("Connect a browser or editor")
        self.pause = Ask("Pause", "Pause for how long", PAUSES, stays=True)
        self.goal = Button("Set a goal")
        self.resume = Button("Resume")
        self.remedies = Remedies(main=True)
        self.end = Button("End the day")
        self.quit = Button(SAYS["quit"])
        self._parts: dict[Press | Last, Ask | Button] = {
            "pause": self.pause, "resume": self.resume, "end": self.end, "quit": self.quit,
            "speak": self.speak,
        }
        self._there: tuple[object, ...] = ()
        """What can be pressed."""
        self._lacks_a_goal = False
        """And nothing at the top asks for one."""
        self._came_by: Literal["key", "mouse"] | None = None
        """How somebody came who is still here while there is nothing to press."""
        self._asked: Press = "pause"
        """What was pressed last."""
        self._waiting = Waiting(self)
        self._waiting.slow.connect(self._say_that_it_waits)
        self._waiting.lost.connect(self._nobody_answered)

        silence, bar = Bar(), Bar()
        silence.put(self.quiet)
        silence.put(self.speak)
        silence.put(self.company)
        bar.put(self.pause)
        bar.put(self.goal)
        bar.put(self.resume)
        bar.put(self.remedies)
        bar.put(self.end, far=True)
        bar.put(self.quit, far=True)
        for part in (*self._parts.values(), self.goal, self.company):
            part.hide()
        column = Column(self, side=GUTTER, top=SNUG, bottom=BLOCK)
        column.put(self.said)
        column.put(silence)
        column.put(bar, TIGHT)

        self.pause.opened.connect(self._make_room)
        self.pause.answered.connect(lambda act: self._do("pause", act))
        for name, act in _ACTS.items():
            button = self._button(name)
            button.clicked.connect(self.pressed)
            button.clicked.connect(lambda _=False, name=name, act=act: self._do(name, act))
        self.goal.clicked.connect(self.pressed)
        self.goal.clicked.connect(self.goal_wanted)
        self.company.clicked.connect(self.pressed)
        self.company.clicked.connect(self.company_wanted)
        self.remedies.wanted.connect(self.remedy_wanted)
        self.remedies.asks.connect(lambda asking: present(self.quit, not asking and "quit" in self._there))
        self.quit.clicked.connect(self.pressed)
        self.quit.clicked.connect(lambda: self.remedy_wanted.emit("quit"))

    def _button(self, name: Press | Last) -> Button:
        part = self._parts[name]
        return part.button if isinstance(part, Ask) else part

    # -- what there is to press ---------------------------------------------

    def tell(self, sight: Sight, *, writes: bool = False) -> None:
        """``writes``: somebody has the line for the goal open, or has just written one."""

        self.quiet.tell(sight.quiet)
        present(self.company, sight.lacks_company)
        self._lacks_a_goal = sight.goal == "" and not (sight.asks or writes)
        self._offer_a_goal()
        there = sight.main, sight.last, sight.remedies, sight.can_speak, sight.to_quit
        if there == self._there:
            return
        self._waiting.hear(there)
        self._keep_still(self._waiting.on)
        self.said.tell("")
        self.pause.close_question()
        self._there = there
        # Once the day is over nothing waits to be done.
        self.resume.set_kind("plain" if sight.last == "quit" else "main")
        offered: set[Press | Last] = {name for name in (sight.main, sight.last) if name is not None}
        if sight.can_speak:
            offered.add("speak")
        for name in offered:
            present(self._parts[name], True)
        self.quit.setText(sight.to_quit)
        self.remedies.offer(sight.remedies)
        self._stay_here(self._first(sight))
        for name, part in self._parts.items():
            if name not in offered:
                present(part, False)

    def _first(self, sight: Sight) -> QWidget | None:
        if sight.remedies:
            return self.remedies.parts[sight.remedies[0]]
        name = sight.main or sight.last
        return self._parts[name] if name else None

    def _stay_here(self, first: QWidget | None) -> None:
        """Whoever is here with the keyboard stays here, at what takes back the last press.

        While Cortex starts or stops there is nothing to press. Then the window has the keyboard,
        and if nobody goes anywhere, it comes back.
        """

        window = self.window()
        at = window.focusWidget()
        if at is not None and self.isAncestorOf(at):
            self._came_by = "key" if is_by_key(at) else "mouse"
        elif at is not window:
            self._came_by = None
        if self._came_by is not None:
            give_keyboard(first or window, by_key=self._came_by == "key")
            deafen(first or window)
        if first is not None:
            self._came_by = None

    def _make_room(self, asking: bool) -> None:
        self.said.tell("")
        present(self.end, not asking and "end" in self._there)
        self._offer_a_goal()
        if asking:
            self.pressed.emit()
        else:
            # It stands where the way out of the question was.
            deafen(self.end)

    def _offer_a_goal(self) -> None:
        present(self.goal, self._lacks_a_goal and not self.pause.is_open)

    # -- pressing -----------------------------------------------------------

    def pause_or_resume(self) -> None:
        """For a key that does so from anywhere in the window, without a question: the same key
        takes it back."""

        if self._waiting.on:
            return
        self.pause.close_question()
        if "pause" in self._there:
            self._do("pause", UNTIL_I_SAY)
        elif "resume" in self._there:
            self._do("resume", RESUME)

    def _do(self, what: Press, act: PauseAct) -> None:
        self._asked = what
        self.said.tell("")
        self._waiting.begin(self._there)
        self._keep_still(True)
        self.paused.emit(act)

    def _say_that_it_waits(self) -> None:
        self.pause.close_question()
        pressed = self._button(self._asked)
        pressed.set_busy(True, _DOES.get(self._asked, ""))
        pressed.notice()

    def _nobody_answered(self) -> None:
        self.pause.close_question()
        self._keep_still(False)
        self.said.tell(IN_VAIN[self._asked])

    def _keep_still(self, still: bool) -> None:
        for name in self._parts:
            self._button(name).set_busy(still)

    # -- being there --------------------------------------------------------

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Neither a question nor what was said about a press waits in a closed window."""

        if not event.spontaneous():
            self.pause.close_question()
            self.said.tell("")
        super().hideEvent(event)


__all__ = ["Foot"]
