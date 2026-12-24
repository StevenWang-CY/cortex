"""A minute with the camera, which somebody asks for: how long it still takes, and what came of it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import LiveText, say
from cortex.apps.desktop_shell.views.keyboard import deafen
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings import look
from cortex.apps.desktop_shell.views.settings.leaf import Section
from cortex.apps.desktop_shell.views.settings.store import MOMENT, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.realtime import LookView
from cortex.services.presentation.words import Calendar

_ABOUT: Final = (
    "For a minute Cortex looks at your face and chest, and says what it could read and how sure"
    " it is. The picture is gone a moment later."
)
_PATIENCE_MS: Final = 15_000
_NOT_OPENED: Final = "The camera has not opened yet. If macOS asks whether Cortex may use it, allow it there."
_NOT_TOLD: Final = "Cortex has not said what came of it. Try once more."


class LookNow(Section):
    """``wanted`` asks for a look, and lets go of it: by the button, or by going elsewhere.

    ``access_wanted`` is for the place in System Settings where the camera can be allowed.
    """

    wanted = Signal(bool)
    access_wanted = Signal()

    def __init__(self, seen: Seen, *, calendar: Callable[[], Calendar], now: Callable[[], int]) -> None:
        super().__init__("Pulse and breathing, from the camera", _ABOUT)
        self._seen, self._calendar, self._now = seen, calendar, now
        self.going = False
        """Somebody has asked for it, and neither has let go nor got an answer."""
        self._until: int | None = None
        """The camera is open, and closes then."""
        self._last = LookView()
        self._allowing = False
        """Somebody has gone from here to where the camera can be allowed."""
        self.button = Button("Look for a minute")
        self.button.clicked.connect(self._press)
        self.when = LiveText("", "body", "ink_3")
        self.trouble = Notice()
        self.trouble.acted.connect(self._go_and_allow_it)
        self.pulse, self.breathing = LiveText("", "body", "ink_2"), LiveText("", "body", "ink_2")
        self.values, bar = QWidget(), QWidget()
        rows, line = Column(self.values), Bar(bar)
        rows.put(Row("Pulse", "", self.pulse))
        rows.put(Row("Breathing", "", self.breathing))
        for part in (self.button, self.when):
            line.put(part)
        self.add(bar, gap=TIGHT)
        self.add(self.trouble, gap=TIGHT)
        self.add(self.values, gap=SNUG)
        self._second = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self._second.timeout.connect(self.show_now)
        self._answer = Waiting(self, lost_ms=_PATIENCE_MS)
        self._answer.lost.connect(self._wait_no_longer)
        self.show_now()

    # -- asking for it, and letting go --------------------------------------

    def _press(self) -> None:
        if self.going:
            self.leave()
            return
        self.going = True
        self.trouble.clear()
        self._answer.begin()
        self.show_now()
        # The same button stops it now, and nobody means that by pressing twice.
        deafen(self.button)
        say(self.when, self.when.text())
        self.wanted.emit(True)

    def leave(self) -> None:
        """Nobody waits for it any more, so the camera has no reason to be open."""

        if self.going:
            self._end()
            self.show_now()
            self.wanted.emit(False)

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Another page, or the window is closed. Whoever only puts it into the Dock may come back."""

        super().hideEvent(event)
        if not event.spontaneous():
            self.leave()
            self.trouble.clear()

    def _end(self) -> None:
        self.going, self._until = False, None
        self._answer.end()

    # -- what comes ---------------------------------------------------------

    def apply(self, view: LookView) -> None:
        """What Cortex says about it: it has opened, it was refused, or this came of it.

        Whoever has let go in the meantime is told nothing more. If the camera has opened all the
        same, the two have crossed, and it has to hear it again.
        """

        if not self.going:
            if view.until is not None:
                self.wanted.emit(False)
            return
        if view == LookView() and self._until is None:
            return  # That was the end of the one before.
        self._end()
        self.going, self._until = view.until is not None, view.until
        if view.at is not None:
            self._last = view
        if view.refused:
            allow = "Open System Settings" if view.by_macos else ""
            self.trouble.tell(f"Not now. {as_said(view.refused)}", allow)
        else:
            self.trouble.clear()
        self.show_now()
        if self._seen.now and view.at is not None:
            say(self.when, f"Pulse {look.pulse(view.pulse)}. Breathing {look.breathing(view.breathing)}.")
        elif self._seen.now and self.going:
            say(self.when, self.when.text())

    def _wait_no_longer(self) -> None:
        if self._until is None:
            # macOS may be asking. It opens as soon as somebody has answered there.
            self.trouble.tell(_NOT_OPENED)
        else:
            self.leave()
            self.trouble.tell(_NOT_TOLD)

    def _go_and_allow_it(self) -> None:
        self._allowing = True
        self.access_wanted.emit()

    def come_back(self) -> None:
        """What macOS has said may not be so any more. The next press tells."""

        if self._allowing:
            self._allowing = False
            self.trouble.clear()

    # -- showing it ---------------------------------------------------------

    def show_now(self) -> None:
        now, told = self._now(), self._last
        when = "" if self.going else look.when(told, now, self._calendar())
        if when:
            self.pulse.tell(look.pulse(told.pulse))
            self.breathing.tell(look.breathing(told.breathing))
        present(self.values, bool(when))
        if self._until is not None:
            self.when.tell(self._count(self._until, now))
        else:
            self.when.tell("Opening the camera…" if self.going else when)
        self.button.setText("Stop" if self.going else "Look for a minute")

    def _count(self, until: int, now: int) -> str:
        """Once more a second later, if somebody can see it. When it is over, what came of it takes
        a moment."""

        rest = until - now
        if rest <= 0:
            if not self._answer.on:
                self._answer.begin()
            return MOMENT
        if self._seen.now:
            self._second.start(rest % 1000 or 1000)
        return look.left(rest)


__all__ = ["LookNow"]
