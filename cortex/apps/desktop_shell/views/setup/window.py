"""The window of the first day."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtCore import QDeadlineTimer, Signal
from PySide6.QtGui import QCloseEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QSpacerItem, QStackedLayout, QVBoxLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, SNUG
from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.theme.typeface import face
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
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import to_update
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, TOP, WIDEST
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.claude import ClaudeStop
from cortex.apps.desktop_shell.views.setup.line import ExampleLine
from cortex.apps.desktop_shell.views.setup.progress import STOPS, Progress
from cortex.apps.desktop_shell.views.setup.stops import (
    AnotherMac,
    FocusAndStrain,
    ProgramsStop,
    SetupStop,
    WhatItDoes,
)
from cortex.services.presentation.words import Calendar

_EDGE: Final = 238
"""Where all text of a page begins, beside the line with the stops."""
_HEIGHT: Final = 620
_NOTICE: Final = 52
"""Room for what may have to be said over the buttons, so that the picture need not go for it."""
_SPARE: Final = 30
"""So much of the margin under the words the picture may take. It has air of its own."""


class SetupWindow(AppWindow):
    """Five questions, and any of them can be passed. Closing it answers none of them. Somebody who
    knows an older Cortex begins at what is new in this one, and once they have seen that, it is
    over. If an editor still has the extension of that one, they are asked about it as well.

    ``finished`` once the window has been closed, with the page of Settings somebody wants to go on
    to, or nothing. Right after that it deletes itself, so whoever has made it lets go of it then.
    ``key_changed``: a key was put into the Keychain just now. What is said to it goes to ``claude``,
    the stop that waits for that.
    """

    finished = Signal(str)
    key_changed = Signal()
    remedy_wanted = Signal(str)
    """While Cortex is not there: a ``Remedy``."""

    def __init__(
        self, progress: Progress, store: Store, programs: Programs, keys: Drawer, *,
        calendar: Callable[[], Calendar], errands: Errands | None = None, first: FirstLook | None = None,
    ) -> None:
        """``first`` says whether the example draws itself when the window opens. It does so in every
        new one."""

        super().__init__("Cortex", (820, _HEIGHT), (640, 480))
        self._progress = progress
        self._store = store
        self._programs = programs
        self._looks_for_old_ones = progress.from_before
        self.claude, another = ClaudeStop(store, keys, errands or Errands(self)), AnotherMac()
        self.claude.key_changed.connect(self.key_changed)
        another.link_wanted.connect(lambda: self._finish("macs"))
        self.news = FocusAndStrain(store, is_new=progress.from_before)
        self.connect_them = ProgramsStop(programs)
        self.stops: list[SetupStop] = [WhatItDoes(), self.news, self.connect_them, self.claude, another]
        self._then = ""
        """Where somebody goes on to."""
        self.route = Route([name for _, name in STOPS], "First steps")
        self.route.chosen.connect(self.go_to)
        self.remedies = Remedies()
        self.remedies.wanted.connect(self.remedy_wanted)
        self.away = Notice(self.remedies)
        self.main = Button("", "main")
        self.main.clicked.connect(lambda: self._press(self.stops[self.here].answer))
        self.aside = Button("")
        self.aside.clicked.connect(lambda: self._press(self.stops[self.here].pass_by))
        self.example = ExampleLine(_EDGE, first or FirstLook({}), calendar)

        beside = QWidget()
        beside.setFixedWidth(_EDGE - SIDE)
        # The first name stands on one line with the first words of the page.
        line = Column(
            beside, side=GUTTER, top=TOP + face("lead").baseline - self.route.baseline, bottom=SNUG
        )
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
            stop.settled.connect(self._make_room)
        above, below, whole = QHBoxLayout(), QHBoxLayout(), QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        for part in (above, below, whole):
            part.setSpacing(0)
        above.addWidget(beside)
        above.addWidget(pages, 1)
        below.addSpacing(_EDGE - SIDE)
        below.addWidget(self._foot(), WIDEST)
        below.addStretch(1)
        self._beside, self._rest = beside, QSpacerItem(0, 0)
        whole.addLayout(above, 1)
        whole.addWidget(self.example)
        whole.addLayout(below)
        whole.addSpacerItem(self._rest)
        self.destroyed.connect(store.listen(self._follow))
        self._seen = Seen(self)
        self._seen.changed.connect(lambda _: self._note_what_was_seen())
        begins = progress.next_after()
        self.go_to(len(STOPS) - 1 if begins is None else begins)

    def _foot(self) -> QWidget:
        """The buttons keep their place, whatever is said over them."""

        foot, acts = QWidget(), Bar()
        foot.setMaximumWidth(WIDEST)
        acts.put(self.main)
        acts.put(self.aside)
        under = Column(foot, side=SIDE, bottom=TOP)
        for edge in self._edges:
            under.put(edge)
        under.put(self.away, SNUG)
        under.put(acts, SNUG)
        return foot

    @property
    def here(self) -> int:
        return self._pages.currentIndex()

    def go_to(self, place: int) -> None:
        """Any stop, in any order."""

        self._pages.setCurrentIndex(place)
        self._make_room()
        self.example.show_at(place)
        self._mean_something_else()
        self.route.show_at(place, self._progress.done)
        for at, edge in enumerate(self._edges):
            present(edge, at == place)
        self._follow()
        if self.focusWidget() is self.aside and self.main.isEnabled():
            # Whoever has gone past one stop with Return goes on with it at the next.
            give_keyboard(self.main, by_key=is_by_key(self.aside))
        if self.isVisible():
            stop = self.stops[place]
            say(stop.first_line, f"{stop.first_line.text()} {stop.about.text()}")
            self._note_what_was_seen()

    def _make_room(self) -> None:
        """What a stop has to say goes before the picture, which is there whole, or not at all. What
        is said, what is drawn and what can be pressed stay together: in a larger window the rest is
        under the buttons."""

        said = self.stops[self.here].content.heightForWidth(min(WIDEST, self.width() - _EDGE + SIDE)) - _SPARE
        buttons = _NOTICE + self.main.sizeHint().height() + SNUG + TOP
        needs = max(said, self._beside.sizeHint().height()) + ExampleLine.HEIGHT + buttons
        fits = needs <= self.height() and self.width() >= ExampleLine.LEAST
        present(self.example, fits)
        self._rest.changeSize(0, max(0, self.height() - max(_HEIGHT, needs)) if fits else 0)
        if (layout := self.layout()) is not None:
            layout.invalidate()

    def apply_others(self, there: bool) -> None:
        """Whether others may see the screen."""

        self.news.apply_others(there)
        self._note_what_was_seen()

    def _note_what_was_seen(self) -> None:
        """What is new was before somebody's eyes, and that is all somebody from before has to hear. A
        window that opens behind a locked screen was not."""

        if self._seen.now and self.stops[self.here] is self.news:
            self.news.was_seen()
            if self._progress.from_before and self.news.is_told:
                self._progress.finish()

    def _mean_something_else(self) -> None:
        """The two buttons do, in the same place, and maybe with the same words. Whoever clicks or
        presses Return several times at once has not seen that yet."""

        self._unseen = QDeadlineTimer(round(1000 * Ask.JUST_NOW))

    def _press(self, act: Callable[[], None]) -> None:
        if self._unseen.hasExpired():
            act()

    def _follow(self) -> None:
        """That Cortex is not there is said where something waits for it, and if somebody can do
        something about it, or it lasts. A few seconds in which it starts are none of that."""

        self._look_for_old_ones()
        away, waits = self._store.away, self.stops[self.here].waits
        remedies = away.remedies if away is not None and waits else ()
        if remedies != self.remedies.offered:
            hand_on(self.away, self.main if self.main.isEnabled() else self.aside)
        self.remedies.offer(remedies)
        if away is not None and waits and (remedies or away.lasts):
            self.away.tell(f"{away.title} {waits}")
        else:
            self.away.clear()
        self._show_foot()

    def _show_foot(self) -> None:
        stop = self.stops[self.here]
        past = "" if stop.waiting else stop.aside
        if self.main.words != stop.main:
            self._mean_something_else()
        self.main.set_busy(bool(stop.waiting), stop.waiting)
        # One that goes gives the keyboard to the other first, and one that comes is there to take it.
        self.main.setText(stop.main or self.main.words)
        self._keep_the_keyboard(ready=stop.ready, past=past)
        self.main.setText(stop.main)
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

    # -- an editor from before ----------------------------------------------

    def _look_for_old_ones(self) -> None:
        """Whoever knows an older Cortex may have its extension in an editor, and that one cannot speak
        to this Cortex. For the browsers a helper is started, so it waits until Cortex has begun."""

        if self._looks_for_old_ones and self._store.running and self.isVisible():
            self._looks_for_old_ones = False
            self._programs.changed.connect(self._ask_about_old_ones)
            self._programs.look()

    def _ask_about_old_ones(self) -> None:
        """Once. They may go on without it, and find it in Settings."""

        if to_update(self._programs.standings):
            self._programs.changed.disconnect(self._ask_about_old_ones)
            self._progress.open_again(self.stops.index(self.connect_them))
            self.route.show_at(self.here, self._progress.done)

    # -- going on -----------------------------------------------------------

    def _leave(self, place: int) -> None:
        """This one is done with. On to the next, or out of here, if somebody is still at it."""

        if self.stops[place].is_told:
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
        if self.news.is_told:
            self._progress.finish()
        self._then = then
        self.close()

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._make_room()

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._look_for_old_ones()

    @called_by_qt
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        super().closeEvent(event)
        # The window that comes next is not to come beside this one.
        self.hide()
        self.finished.emit(self._then)
        self.deleteLater()


__all__ = ["SetupWindow"]
