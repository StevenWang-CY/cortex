"""The places of the window, and what each of them is joined to.

Today is there from the beginning. The other two are loaded and built when somebody goes there
for the first time: Days by ``days.py``, Settings by ``settings.py``.

There is a function for each page. It builds the page, says whose documents it draws, and
whom its buttons reach. That is all anybody has to read to know what a page is connected to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings.kept import Preferences
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.realtime import PageName
from cortex.services.keeping.local_time import this_mac

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.days.page import DaysPage
    from cortex.apps.desktop_shell.views.settings.page import SettingsPage


MET: Final = "met"
"""A browser or an editor has been connected at least once."""


@dataclass(frozen=True, slots=True)
class Shared:
    """What there is one of in the whole app, whichever window uses it."""

    cortex: Presenter
    config: CortexConfig
    store: Store
    programs: Programs
    keys: Drawer
    errands: Errands
    kept: Preferences
    remedy: Callable[[str], None]
    """Do what helps while Cortex is not there: a ``Remedy``."""
    clock: Callable[[], int] = this_moment


def main_window(shared: Shared) -> MainWindow:
    def days() -> DaysPage:
        from cortex.apps.desktop_shell.app.days import days

        return days(shared)

    def settings() -> SettingsPage:
        from cortex.apps.desktop_shell.app.settings import settings

        return settings(shared)

    window = MainWindow(today(shared), days, settings, shared.kept)
    window.remedy_wanted.connect(shared.remedy)
    window.today.company_wanted.connect(lambda: window.show_place("settings", "programs"))
    return window


def today(shared: Shared) -> TodayPage:
    cortex, page = shared.cortex, TodayPage(shared.kept, calendar=this_mac, clock=shared.clock)
    page.goal_set.connect(cortex.set_goal)
    page.paused.connect(cortex.pause)
    page.picked.connect(cortex.pick_up)
    page.picked_for_tomorrow.connect(lambda row: cortex.pick_up((row,), tomorrow=True))
    page.said.connect(cortex.say_how_it_was)
    page.remedy_wanted.connect(shared.remedy)
    cortex.standing.follow(lambda now: page.apply_away(now.away))
    cortex.day.follow(page.apply_day)
    _say_while_nobody_is_connected(shared, page)
    say_when_it_is_seen(shared, page, "today")
    return page


def _say_while_nobody_is_connected(shared: Shared, page: TodayPage) -> None:
    """Until a browser or an editor was there for the first time. One that is closed comes back by
    itself, and whoever wants no suggestions misses none."""

    company, store, kept = shared.cortex.company, shared.store, shared.kept

    def tell(_: object = None) -> None:
        if company.last is not None and company.last.programs:
            kept[MET] = "yes"
        page.apply_alone(company.last is not None and MET not in kept and store.now.suggestions)

    company.follow(tell)
    store.listen(tell)


def say_when_it_is_seen(shared: Shared, page: QWidget, name: PageName) -> None:
    """Cortex looks more often whether others can see it too. When it was started again it knows
    nothing of it any more."""

    cortex, seen = shared.cortex, Seen(page)
    seen.changed.connect(lambda now: cortex.watch_page(name, on=now))

    def begins_again(standing: Standing) -> None:
        if standing.running == "running" and seen.now:
            cortex.watch_page(name, on=True)

    cortex.standing.follow(begins_again)


__all__ = ["MET", "Shared", "main_window", "say_when_it_is_seen"]
