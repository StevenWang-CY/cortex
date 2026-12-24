"""The window of the first day."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtCore import QDeadlineTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QHBoxLayout, QStackedLayout, QVBoxLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.stops import Route
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, hand_on, is_by_key
from cortex.apps.desktop_shell.views.now import while_away
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, TOP, WIDEST
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.progress import STOPS, Progress
from cortex.apps.desktop_shell.views.setup.stops import (
    AnotherMac,
    ClaudeStop,
    FocusAndStrain,
    ProgramsStop,
    SetupStop,
    WhatItDoes,
)

_LINE: Final = 226


class SetupWindow(AppWindow):
    """Five questions, and any of them can be passed. Closing it answers none of them, except for
    somebody who knows an older Cortex: they are shown what is new once.

    ``finished`` once somebody has been to the end, with the page of Settings they want to go
    on to, or nothing. Right after that the window deletes itself, so whoever has made it lets
    go of it then. ``key_changed``: a key was put into the Keychain just now.
    """

    finished = Signal(str)
    key_changed = Signal()
    start_wanted = Signal()

    def __init__(
        self, progress: Progress, store: Store, programs: Programs, keys: Drawer, *,
        errands: Errands | None = None, first: FirstLook | None = None,
    ) -> None:
        """``first`` says whether the example draws itself. It does once, in every new window."""

        super().__init__("Cortex", (820, 560), (640, 480))
        self._progress = progress
        self._store = store
        claude, another = ClaudeStop(store, keys, errands or Errands(self)), AnotherMac()
        claude.key_changed.connect(self.key_changed)
        another.link_wanted.connect(lambda: self._finish("macs"))
        self.stops: list[SetupStop] = [
            WhatItDoes(first or FirstLook({})), FocusAndStrain(store), claude,
            ProgramsStop(programs), another,
        ]
        self.route = Route([name for _, name in STOPS], "First steps")
        self.route.chosen.connect(self.go_to)
        self.away = Notice()
        self.away.acted.connect(self.start_wanted)
        self.main = Button("", "main")
        self.main.clicked.connect(lambda: self._press(self.stops[self.here].answer))
        self.aside = Button("")
        self.aside.clicked.connect(lambda: self._press(partial(self._leave, self.here)))

        beside = QWidget()
        beside.setFixedWidth(_LINE)
        line = Column(beside, side=28, top=27, bottom=SNUG)
        line.put(self.route)
        # Qt puts the stop that is shown behind its neighbours, and macOS reads in that order. So
        # the stops have a place of their own, before the buttons.
        pages = QWidget()
        self._pages = QStackedLayout(pages)
        self._edges = [Edge(stop) for stop in self.stops]
        for place, stop in enumerate(self.stops):
            self._pages.addWidget(stop)
            stop.left.connect(partial(self._leave, place))
            stop.changed.connect(self._show_foot)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self._above())
        right.addWidget(pages, 1)
        right.addWidget(self._foot())
        whole = QHBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addWidget(beside)
        whole.addLayout(right, 1)
        self.destroyed.connect(store.listen(self._follow))
        begins = progress.next_after()
        self.go_to(len(STOPS) - 1 if begins is None else begins)

    def _above(self) -> QWidget:
        above = QWidget()
        above.setMaximumWidth(WIDEST)
        Column(above, side=SIDE).put(self.away, SNUG)
        return above

    def _foot(self) -> QWidget:
        foot, acts = QWidget(), Bar()
        foot.setMaximumWidth(WIDEST)
        acts.put(self.main)
        acts.put(self.aside)
        under = Column(foot, side=SIDE, bottom=TOP)
        for edge in self._edges:
            under.put(edge)
        under.put(acts, SNUG)
        return foot

    @property
    def here(self) -> int:
        return self._pages.currentIndex()

    def go_to(self, place: int) -> None:
        """Any stop, in any order."""

        self._pages.setCurrentIndex(place)
        self._mean_something_else()
        self.route.show_at(place, self._progress.done)
        for at, edge in enumerate(self._edges):
            present(edge, at == place)
        self._follow()
        if self.isVisible():
            stop = self.stops[place]
            say(stop.first_line, f"{stop.first_line.text()} {stop.about.text()}")

    def _mean_something_else(self) -> None:
        """The two buttons do, in the same place, and maybe with the same words. Whoever clicks or
        presses Return several times at once has not seen that yet."""

        self._unseen = QDeadlineTimer(round(1000 * Ask.JUST_NOW))

    def _press(self, act: Callable[[], None]) -> None:
        if self._unseen.hasExpired():
            act()

    def _follow(self) -> None:
        away = self._store.away
        if not self._store.stopped:
            hand_on(self.away, self.main if self.main.isEnabled() else self.aside)
        if away is None:
            self.away.clear()
        else:
            title, text = away
            if away == while_away("stopped"):
                # It has kept nothing yet that could be safe.
                text = self.stops[self.here].meanwhile
            self.away.tell(f"{title} {text}", "Start Cortex" if self._store.stopped else "")
        self._show_foot()

    def _show_foot(self) -> None:
        stop = self.stops[self.here]
        past = "" if stop.waiting else stop.aside
        if self.main.words != stop.main:
            self._mean_something_else()
        self.main.set_busy(bool(stop.waiting), stop.waiting)
        self.main.setText(stop.main)
        self._keep_the_keyboard(ready=stop.ready, past=past)
        self.main.setEnabled(stop.ready)
        self.aside.setText(past)

    def _keep_the_keyboard(self, *, ready: bool, past: str) -> None:
        """Whoever goes from stop to stop with Return stays at these two buttons."""

        at = self.focusWidget()
        if at is self.main and not ready and past:
            self.aside.setText(past)
            give_keyboard(self.aside, by_key=is_by_key(at))
        elif at is self.aside and ready and not past:
            self.main.setEnabled(True)
            give_keyboard(self.main, by_key=is_by_key(at))

    # -- going on -----------------------------------------------------------

    def _leave(self, place: int) -> None:
        """This one is done with. On to the next, or out of here, if somebody is still at it."""

        self._progress.leave(place)
        after = self._progress.next_after(place)
        if place != self.here:
            self.route.show_at(self.here, self._progress.done)
        elif after is not None:
            self.go_to(after)
        else:
            self._finish("")

    def _finish(self, then: str) -> None:
        self._progress.leave(self.here)
        self._progress.finish()
        self.close()
        self.finished.emit(then)
        self.deleteLater()

    @called_by_qt
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._progress.from_before:
            self._progress.finish()
        super().closeEvent(event)


__all__ = ["SetupWindow"]
