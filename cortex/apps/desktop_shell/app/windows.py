"""Which windows there are, and what makes each of them come.

None is built before that. The main window comes when somebody opens Cortex, the card when
there is a suggestion, the breathing screen when a break begins, and the window of the first
day for whoever has not been to its end. The mark in the menu bar is always there.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.pages import Shared, main_window
from cortex.apps.desktop_shell.views.menubar.menu import MenuBar
from cortex.apps.desktop_shell.views.settings.page import PLACES
from cortex.apps.desktop_shell.views.setup.progress import Progress
from cortex.apps.desktop_shell.views.setup.window import SetupWindow
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.schemas import realtime
from cortex.libs.schemas.views import SuggestionView
from cortex.services.keeping.local_time import this_mac

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen


logger = logging.getLogger(__name__)


class Windows(QObject):
    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._shared = shared
        self._main: MainWindow | None = None
        self.first_day: SetupWindow | None = None
        self._card: SuggestionCard | None = None
        self._breathing: BreathingScreen | None = None

        cortex = shared.cortex
        cortex.settings.follow(shared.store.hear)
        cortex.company.follow(shared.programs.hear)
        cortex.standing.follow(self._stand)
        self.menu = self._menu()
        cortex.suggestion.follow(self._suggest)
        cortex.called.follow(self.show)
        cortex.breathe = self._breathe

    def _stand(self, now: Standing) -> None:
        if now.running != "running":
            self._shared.store.lose(now.running, *now.words)
            self._shared.programs.hear(realtime.Connected(programs=[]))

    # -- the menu bar -------------------------------------------------------

    def _menu(self) -> MenuBar:
        shared, cortex = self._shared, self._shared.cortex
        menu = MenuBar(self, calendar=this_mac, now=shared.now)
        menu.paused.connect(cortex.pause)
        menu.open_wanted.connect(self.show)
        menu.settings_wanted.connect(lambda: self.show("settings"))
        menu.suggestion_wanted.connect(self._review)
        menu.start_wanted.connect(shared.start)
        menu.quit_wanted.connect(shared.quit)
        menu.menu.aboutToShow.connect(lambda: menu.apply_suggestion(self._has_a_suggestion))
        cortex.standing.follow(lambda now: menu.apply_running(now.running, *now.words))
        cortex.day.follow(menu.apply_day)
        return menu

    # -- the window ---------------------------------------------------------

    @property
    def main(self) -> MainWindow:
        if self._main is None:
            self._main = main_window(self._shared)
        return self._main

    def show(self, page: str = "") -> None:
        """Somebody wants to see Cortex, or a page of its settings. Whoever is still at the first
        day goes on with that."""

        if self.first_day is not None and self.first_day.isVisible():
            self.first_day.raise_()
            self.first_day.activateWindow()
            return
        if page == "settings":
            self.main.show_place("settings")
        elif page in dict(PLACES):
            self.main.show_place("settings", page)
        else:
            self.main.show_place(self.main.place)

    # -- the first day ------------------------------------------------------

    def show_first_day(self) -> bool:
        """Says whether there is anything of it left."""

        progress, shared = Progress(), self._shared
        if progress.is_over:
            return False
        window = SetupWindow(progress, shared.store, shared.programs, shared.keys, errands=shared.errands)
        window.key_changed.connect(lambda: shared.cortex.change({"new_key": True}))
        window.start_wanted.connect(shared.start)
        window.finished.connect(self._first_day_is_over)
        self.first_day = window
        window.show()
        window.activateWindow()
        return True

    def _first_day_is_over(self, page: str) -> None:
        # It deletes itself now.
        self.first_day = None
        self.show(page)

    # -- the card -----------------------------------------------------------

    def _suggest(self, view: SuggestionView) -> None:
        if self._card is not None or view.phase != "gone":
            self.card.apply(view)

    @property
    def card(self) -> SuggestionCard:
        if self._card is None:
            cortex = self._shared.cortex
            self._card = card = SuggestionCard(self._shared.now)
            card.pressed.connect(cortex.press)
            cortex.day.follow(lambda day: card.hide_words(day.hide_words))
            cortex.standing.follow(lambda now: None if now.running == "running" else card.forget())
        return self._card

    @property
    def _has_a_suggestion(self) -> bool:
        return self._card is not None and self._card.can_be_asked_for

    def _review(self) -> None:
        if self._card is not None:
            self._card.focus_for_review()

    # -- a break ------------------------------------------------------------

    def _breathe(self, asked: realtime.BreathingScreen) -> realtime.BreathingDone:
        """It has the whole screen, and this comes back when it is closed. Everything else goes
        on meanwhile."""

        elapsed, completed = self.breathing.run()
        return realtime.BreathingDone(elapsed_seconds=max(0.0, elapsed), completed=completed)

    @property
    def breathing(self) -> BreathingScreen:
        if self._breathing is None:
            # It brings the sound with it, and most starts of the app never need that.
            from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen

            cortex = self._shared.cortex
            self._breathing = BreathingScreen(self._shared.kept)
            self._breathing.camera_wanted.connect(lambda on: cortex.show_the_camera(on=on, breathing=True))
            cortex.breath.follow(self._breathing.hear)
        return self._breathing

    # -- the end ------------------------------------------------------------

    def make_way(self) -> None:
        """Cortex is ending. What covers the screen, or asks for something, goes first."""

        if self._breathing is not None:
            self._breathing.close()
        if self._card is not None:
            self._card.forget()

    @property
    def built(self) -> tuple[QWidget, ...]:
        """Those that somebody has needed so far."""

        return tuple(
            window for window in (self._main, self.first_day, self._card, self._breathing) if window is not None
        )

    def build_all(self) -> None:
        """Every window, without showing one. Where something was left out when the app was packed,
        this fails, and not somebody's first suggestion."""

        logger.info("startup.windows built=%d", len({self.main, self.card, self.breathing}))


__all__ = ["Windows"]
