"""The last line of the page: the one thing to press about all this, and the way to the end."""

from __future__ import annotations

from typing import Literal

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
from cortex.apps.desktop_shell.views.today.model import (
    END_OF_DAY,
    IN_VAIN,
    PAUSES,
    RESUME,
    UNTIL_I_SAY,
    Press,
)
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import PauseAct


class Foot(QWidget):
    """What there is to press. After a press all of it waits for the answer. If there is none,
    that is said above the buttons, until something is pressed again or has changed."""

    paused = Signal(object)
    start_wanted = Signal()
    quit_wanted = Signal()
    pressed = Signal()
    """One of the buttons, whatever comes of it: somebody has gone on from the page above."""

    def __init__(self) -> None:
        super().__init__()
        self.said = LiveText("", "body", "ink_2", aloud=True)
        self.pause = Ask("Pause", "Pause for how long", PAUSES, "Keep going", kind="main")
        self.resume = Button("Resume", "main")
        self.start = Button("Start Cortex", "main")
        self.end = Button("End the day")
        self.quit = Button("Quit Cortex")
        self._parts: dict[Press, Ask | Button] = {
            "pause": self.pause, "resume": self.resume, "start": self.start, "end": self.end,
            "quit": self.quit,
        }
        self._there: tuple[Press | None, Press | None] = None, None
        """What can be pressed: the main thing at the left, and what stands at the right."""
        self._came_by: Literal["key", "mouse"] | None = None
        """How somebody came who is still here while there is nothing to press."""
        self._asked: Press = "pause"
        """What was pressed last."""
        self._waiting = Waiting(self)
        self._waiting.lost.connect(self._nobody_answered)

        bar = Bar()
        for name, part in self._parts.items():
            part.hide()
            bar.put(part, far=name in ("end", "quit"))
        column = Column(self, side=GUTTER, top=SNUG, bottom=BLOCK)
        column.put(self.said)
        column.put(bar, TIGHT)

        self.pause.opened.connect(self._make_room)
        self.pause.answered.connect(lambda act: self._do("pause", act))
        acts: dict[Press, PauseAct | None] = {
            "resume": RESUME, "end": END_OF_DAY, "start": None, "quit": None,
        }
        for name, act in acts.items():
            self._button(name).clicked.connect(self.pressed)
            self._button(name).clicked.connect(lambda _=False, name=name, act=act: self._do(name, act))

    def _button(self, name: Press) -> Button:
        part = self._parts[name]
        return part.button if isinstance(part, Ask) else part

    # -- what there is to press ---------------------------------------------

    def tell(self, main: Press | None, last: Press | None) -> None:
        there = main, last
        if there == self._there:
            return
        self._waiting.hear(there)
        self._keep_still(self._waiting.on)
        self.said.tell("")
        self.pause.close_question()
        before, self._there = self._there, there
        for name in there:
            if name:
                present(self._parts[name], True)
        self._stay_here(self._parts[main] if main else self._parts[last] if last else None)
        for name in before:
            if name and name not in there:
                present(self._parts[name], False)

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
        if asking:
            self.pressed.emit()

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

    def _do(self, what: Press, act: PauseAct | None) -> None:
        self._asked = what
        self.said.tell("")
        self._waiting.begin(self._there)
        self._keep_still(True)
        self._button(what).set_busy(True, {"pause": "Pausing…", "start": "Starting…"}.get(what, ""))
        if act is not None:
            self.paused.emit(act)
        elif what == "start":
            self.start_wanted.emit()
        else:
            self.quit_wanted.emit()

    def _nobody_answered(self) -> None:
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
