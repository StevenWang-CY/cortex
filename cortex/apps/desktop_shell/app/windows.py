"""Which windows there are, and what makes each of them come.

None is built before that, or even loaded. The main window comes when somebody opens Cortex, the
card when there is a suggestion, the window of a request when somebody wants to read what Claude
would get about that, the breathing screen when a break begins, a question if they have asked to be
asked, and the window of the first day for whoever has not been to its end. The mark in the menu bar
is always there.

If one of them cannot be built, all the others are there, Cortex works, and the menu says it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import wraps
from typing import TYPE_CHECKING, Concatenate, ParamSpec, TypeVar

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.pages import Shared, main_window
from cortex.apps.desktop_shell.bootstrap import has_log
from cortex.apps.desktop_shell.mistakes import apart, note
from cortex.apps.desktop_shell.views.menubar.menu import MenuBar
from cortex.apps.desktop_shell.views.setup.progress import Progress
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.schemas import realtime
from cortex.libs.schemas.views import QuestionView, RequestView, SuggestionView
from cortex.services.keeping.local_time import this_mac

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen
    from cortex.apps.desktop_shell.views.claude.window import RequestWindow
    from cortex.apps.desktop_shell.views.question import QuestionSheet
    from cortex.apps.desktop_shell.views.setup.window import SetupWindow
    from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard


logger = logging.getLogger(__name__)

T = TypeVar("T")
P = ParamSpec("P")


def _one_of_them(show: Callable[Concatenate[Windows, P], T]) -> Callable[Concatenate[Windows, P], T | None]:
    """For whatever builds a window, or shows it. ``None`` if that has failed."""

    name = show.__qualname__

    @wraps(show)
    def shown(self: Windows, /, *what: P.args, **named: P.kwargs) -> T | None:
        try:
            done = show(self, *what, **named)
        except Exception as error:
            note(name, error)
            self._lack(name)
            return None
        self._lack(name, no_longer=True)
        return done

    return shown


class Windows(QObject):
    def __init__(self, shared: Shared) -> None:
        super().__init__()
        self._shared = shared
        self._main: MainWindow | None = None
        self.first_day: SetupWindow | None = None
        self._had_a_first_day = False
        self._card: SuggestionCard | None = None
        self._request: RequestWindow | None = None
        self._breathing: BreathingScreen | None = None
        self._question: QuestionSheet | None = None
        self._lacking: set[str] = set()

        cortex = shared.cortex
        cortex.settings.follow(shared.store.hear)
        cortex.company.follow(shared.programs.hear)
        cortex.standing.follow(self._stand)
        self.menu = apart(self._menu)
        cortex.suggestion.follow(self._suggest)
        cortex.requests.follow(self._show_a_request)
        cortex.question.follow(self._ask)
        cortex.called.follow(self.show)
        cortex.breathe = self._breathe

    def _stand(self, now: Standing) -> None:
        if now.away is None:
            apart(self._shared.store.find)
        else:
            apart(self._shared.store.lose, now.away)
            apart(self._shared.programs.hear, realtime.Connected(programs=[]))

    def _lack(self, window: str, *, no_longer: bool = False) -> None:
        """Somebody wanted this one, and it could not be shown."""

        self._lacking = self._lacking - {window} if no_longer else self._lacking | {window}
        if self.menu is not None:
            apart(self.menu.apply_missing, bool(self._lacking), log=has_log())

    # -- the menu bar -------------------------------------------------------

    def show_the_mark(self) -> bool:
        """Says whether there is one."""

        if self.menu is not None:
            self.menu.show()
        return self.menu is not None

    def _menu(self) -> MenuBar:
        shared, cortex = self._shared, self._shared.cortex
        menu = MenuBar(self, calendar=this_mac, clock=shared.clock)
        menu.paused.connect(cortex.pause)
        menu.open_wanted.connect(self.show)
        menu.settings_wanted.connect(lambda: self.show("settings"))
        menu.suggestion_wanted.connect(self._review)
        menu.remedy_wanted.connect(shared.remedy)
        menu.menu.aboutToShow.connect(lambda: menu.apply_suggestion(self._has_a_suggestion))
        cortex.standing.follow(lambda now: menu.apply_away(now.away))
        cortex.day.follow(menu.apply_day)
        return menu

    # -- the window ---------------------------------------------------------

    @property
    def main(self) -> MainWindow:
        if self._main is None:
            self._main = main_window(self._shared)
        return self._main

    @_one_of_them
    def show(self, page: str = "") -> None:
        """Somebody wants to see Cortex, or a page of its settings. What they have not been told
        yet comes before that, once: the first day, or what is new since the Cortex they know."""

        if self._begins_with_the_first_day():
            return
        if page == "settings":
            self.main.show_place("settings")
        elif page and page in _pages_of_the_settings():
            self.main.show_place("settings", page)
        else:
            self.main.show_place(self.main.place)

    # -- the first day ------------------------------------------------------

    @_one_of_them
    def _begins_with_the_first_day(self) -> bool:
        """Show its window, if there is anything of it left. Whoever closes that has seen it for
        this time."""

        if self.first_day is None:
            if self._had_a_first_day:
                return False
            if (progress := Progress()).is_over:
                # Whatever was to be read there was read.
                self._shared.store.let_go_of_own_sites()
                return False
            self._had_a_first_day = True
            self.first_day = self._the_first_day(progress)
        self.first_day.come_forward()
        return True

    def _the_first_day(self, progress: Progress) -> SetupWindow:
        from cortex.apps.desktop_shell.views.setup.window import SetupWindow

        shared = self._shared
        window = SetupWindow(
            progress, shared.store, shared.programs, shared.keys, calendar=this_mac, errands=shared.errands,
        )
        window.key_changed.connect(lambda: shared.cortex.change({"new_key": True}))
        window.destroyed.connect(shared.cortex.claude.follow(lambda now: window.claude.apply(now)))
        window.destroyed.connect(shared.cortex.day.follow(lambda day: window.apply_others(day.hide_words)))
        window.remedy_wanted.connect(shared.remedy)
        window.finished.connect(self._go_on_after_the_first_day)
        return window

    def _go_on_after_the_first_day(self, page: str) -> None:
        # It deletes itself now.
        self.first_day = None
        self.show(page)

    # -- the card -----------------------------------------------------------

    @_one_of_them
    def _suggest(self, view: SuggestionView) -> None:
        if self._card is not None or view.phase != "gone":
            self.card.apply(view)

    @property
    def card(self) -> SuggestionCard:
        if self._card is None:
            from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard

            cortex = self._shared.cortex
            self._card = card = SuggestionCard(self._shared.clock, self._shared.kept)
            card.pressed.connect(cortex.press)
            cortex.day.follow(lambda day: card.hide_words(day.hide_words))
            cortex.standing.follow(lambda now: None if now.running == "running" else card.forget())
        return self._card

    @property
    def _has_a_suggestion(self) -> bool:
        return self._card is not None and self._card.can_be_asked_for

    @_one_of_them
    def _review(self) -> None:
        if self._card is not None:
            self._card.focus_for_review()

    # -- a request about it --------------------------------------------------

    @_one_of_them
    def _show_a_request(self, view: RequestView) -> None:
        """What is about no suggestion belongs to the page of Settings where somebody asked."""

        if view.about and (self._request is not None or view.phase != "gone"):
            self.request.hear(view)

    @property
    def request(self) -> RequestWindow:
        if self._request is None:
            from cortex.apps.desktop_shell.views.claude.window import RequestWindow

            cortex = self._shared.cortex
            self._request = window = RequestWindow(self._shared.store)
            window.request.pressed.connect(cortex.press_request)
            window.reads.connect(self.card.step_aside)
            cortex.standing.follow(lambda now: None if now.running == "running" else window.lose())
        return self._request

    # -- a question ----------------------------------------------------------

    @_one_of_them
    def _ask(self, view: QuestionView) -> None:
        if self._question is not None or view.id:
            self.question.apply(view)

    @property
    def question(self) -> QuestionSheet:
        if self._question is None:
            from cortex.apps.desktop_shell.views.question import QuestionSheet

            cortex = self._shared.cortex
            self._question = sheet = QuestionSheet(self._shared.clock)
            sheet.said.connect(cortex.say_how_it_was)
            cortex.day.follow(lambda day: sheet.hide_words(day.hide_words))
            cortex.standing.follow(lambda now: None if now.running == "running" else sheet.forget())
        return self._question

    # -- a break ------------------------------------------------------------

    @_one_of_them
    def _breathe(self, asked: realtime.BreathingScreen) -> realtime.BreathingDone:
        """It has the whole screen, and this comes back when it is closed. Everything else goes
        on meanwhile."""

        elapsed, completed = self.breathing.run()
        return realtime.BreathingDone(elapsed_seconds=max(0.0, elapsed), completed=completed)

    @property
    def breathing(self) -> BreathingScreen:
        if self._breathing is None:
            from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen

            cortex = self._shared.cortex
            self._breathing = BreathingScreen(self._shared.kept)
            self._breathing.camera_wanted.connect(lambda on: cortex.show_the_camera(on=on, breathing=True))
            cortex.breath.follow(self._breathing.hear)
        return self._breathing

    # -- the end ------------------------------------------------------------

    def make_way(self) -> None:
        """Cortex is ending. What covers the screen goes first. Whatever asks for something goes by
        itself, as soon as it hears that Cortex is on its way out."""

        if self._main is not None:
            apart(self._main.leave)
        if self._breathing is not None:
            apart(self._breathing.close)

    @property
    def built(self) -> tuple[QWidget, ...]:
        """Those that somebody has needed so far."""

        every = (
            self._main, self.first_day, self._card, self._request, self._breathing, self._question,
        )
        return tuple(window for window in every if window is not None)

    def build_all(self) -> None:
        """Every window and every page, without showing one. Where something was left out when the
        app was packed, this fails, and not somebody's first suggestion."""

        windows = {self.main, self.card, self.request, self.breathing, self.question}
        logger.info("startup.windows built=%d pages=%d", len(windows), self.main.build_all())


def _pages_of_the_settings() -> dict[str, str]:
    """Whoever asks for the window may name one of them. A browser only says "dashboard"."""

    from cortex.apps.desktop_shell.views.settings.page import PLACES

    return dict(PLACES)


__all__ = ["Windows"]
