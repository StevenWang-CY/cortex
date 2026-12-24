"""Diagnostics: whether everything works, a look with the camera, and how to report a problem."""

from __future__ import annotations

import platform
from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QTimer, Signal

from cortex._version import VERSION
from cortex.apps.desktop_shell.theme.metrics import SNUG, TIGHT
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.settings import health, speaking
from cortex.apps.desktop_shell.views.settings.diagnostics_parts import Events, Needs, Report
from cortex.apps.desktop_shell.views.settings.health import Health, Helps, System
from cortex.apps.desktop_shell.views.settings.leaf import Leaf
from cortex.apps.desktop_shell.views.settings.look_now import LookNow
from cortex.apps.desktop_shell.views.settings.macs_sight import still
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.realtime import LookView, StateUpdatePayload
from cortex.libs.schemas.views import MacsView, Quieted
from cortex.services.presentation.words import Calendar, sentence

_SILENT_MS: Final = 10_000
"""Cortex speaks every five seconds. What is older than this says nothing about now."""
_GO: Final[dict[Helps, str]] = {
    "": "", "macs": "Go to Your Macs", "programs": "Go to Browser and editor",
}


class DiagnosticsPage(Leaf):
    """``watching`` asks for ``STATE_UPDATE``, and lets go of it as soon as nobody can see the page.

    ``look_wanted`` asks for a minute with the camera, or lets go of one: only somebody who
    presses for it opens the camera, never this page. ``camera_access_wanted`` is for the place in
    System Settings where it can be allowed. ``page_wanted`` is an address to open in the browser,
    ``log_wanted`` the folder with the log, and ``licences_wanted`` what others have made of Cortex.
    """

    watching = Signal(bool)
    look_wanted = Signal(bool)
    camera_access_wanted = Signal()
    page_wanted = Signal(str)
    log_wanted = Signal()
    licences_wanted = Signal()

    def __init__(
        self, store: Store, *, calendar: Callable[[], Calendar], system: System | None = None,
        clock: Callable[[], int] = this_moment,
    ) -> None:
        super().__init__(aloud=True)
        self._store = store
        self._calendar, self._clock = calendar, clock
        self._system = system or this_system()
        self._running = store.running
        self._update: StateUpdatePayload | None = None
        self._heard = 0
        """When that came."""
        self._silent = False
        self._quieted: Quieted | None = None
        self._macs: MacsView | None = None

        self.remedies = Remedies()
        self.remedies.wanted.connect(self.remedy_wanted)
        self.help = Button("")
        self.help.clicked.connect(lambda: self.place_wanted.emit(health.first_line(self.health).helps))
        self.needs = Needs()
        self.look = LookNow(self.seen, calendar=calendar, clock=clock)
        self.look.wanted.connect(self.look_wanted)
        self.look.access_wanted.connect(self.camera_access_wanted)
        self.back.connect(self.look.come_back)
        self.events = Events()
        self.report = Report(store, self._system, self._facts)
        self.report.page_wanted.connect(self.page_wanted)
        self.report.log_wanted.connect(self.log_wanted)
        self.report.licences_wanted.connect(self.licences_wanted)
        self.add(self.remedies, SNUG)
        self.add(self.help, TIGHT)
        for section in (self.needs, self.look, self.events, self.report):
            self.add(section)

        self._late = QTimer(self, singleShot=True, interval=_SILENT_MS)
        self._late.timeout.connect(self._fall_silent)
        self.seen.changed.connect(self._watch)
        self.destroyed.connect(store.listen(self._follow))
        self._show()

    # -- asking, and not asking any more ------------------------------------

    def _watch(self, seen: bool) -> None:
        """What stands here stays for whoever looks away for a moment."""

        if seen:
            if self._clock() - self._heard > _SILENT_MS:
                self._update = None
            self._begin_to_wait()
            self._show()
        else:
            self._late.stop()
        self.watching.emit(seen)

    def _begin_to_wait(self) -> None:
        self._silent = False
        if self.seen.now:
            self._late.start()

    def _fall_silent(self) -> None:
        self._silent, self._update = True, None
        self._show()

    # -- what comes ---------------------------------------------------------

    def apply_state(self, update: StateUpdatePayload) -> None:
        """One that comes after somebody has left is dropped."""

        if self.seen.now:
            self._begin_to_wait()
            self._update, self._heard = update, self._clock()
            self._show()

    def apply_look(self, look: LookView) -> None:
        """How it stands with the look that somebody has asked for."""

        self.look.apply(look)

    def apply_macs(self, view: MacsView, *, anew: bool = False) -> None:
        """An older one is ignored, unless Cortex has been started ``anew``."""

        if anew or self._macs is None or view.rev >= self._macs.rev:
            self._macs = still(None if anew else self._macs, view)
            self._show()

    def apply_quieted(self, quieted: Quieted | None) -> None:
        """Of the day's document: whether Cortex is paused or keeps quiet, in its own words."""

        self._quieted = quieted
        self._show()

    def _follow(self) -> None:
        """The settings, or whether Cortex is there at all."""

        before, self._running = self._running, self._store.running
        if not self._running:
            self._update = None
        elif not before:
            # Whoever has just started does not know that somebody is looking.
            self._begin_to_wait()
            if self.seen.now:
                self.watching.emit(True)
        self._show()

    # -- showing it ---------------------------------------------------------

    @property
    def health(self) -> Health:
        store, quieted = self._store, self._quieted
        quiet = quieted is not None and quieted.kind == "quiet"
        return Health(
            away=store.away, paused=None if quiet else quieted,
            silent=self._silent, update=self._update, troubles=store.troubles, macs=self._macs,
            resting=self._resting(),
        )

    def _resting(self) -> str:
        """Why Cortex says nothing by itself just now, if that is how somebody wants it."""

        if self._quieted is not None and self._quieted.kind == "quiet":
            return sentence(self._quieted.title)
        chosen = self._store.now
        return "" if speaking.would_speak(chosen) else speaking.first_line(chosen)[0]

    def _show(self) -> None:
        now = self.health
        said = health.first_line(now)
        self.first_line.tell(said.line)
        self.about.setText(said.about)
        # The way to the log stands further down, whatever has happened.
        remedies = tuple(one for one in now.away.remedies if one != "log") if now.away is not None else ()
        self.have(self.remedies, bool(remedies))
        self.remedies.offer(remedies)
        self.have(self.help, bool(said.helps))
        self.help.setText(_GO[said.helps])
        self.needs.show_health(now)
        # Whoever pauses Cortex has closed the camera, too.
        self.have(self.look, now.awake)
        self.look.show_now()
        self.events.show_events(now.update.happened if now.update is not None else (), self._when)

    def _when(self, at: int) -> str:
        return self._calendar().when(at, self._clock()).removeprefix("at ")

    def _facts(self) -> str:
        """What a report would say at this moment."""

        return health.report(self._system, self.health, self._calendar())


def this_system() -> System:
    return System(VERSION, platform.mac_ver()[0] or platform.release(), platform.machine())


__all__ = ["DiagnosticsPage", "this_system"]
