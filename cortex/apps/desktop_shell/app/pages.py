"""The places of the window, and what each of them is joined to.

There is a function for each page. It builds the page, says whose documents it draws, and
whom its buttons reach. That is all anybody has to read to know what a page is connected to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app import at_login, elsewhere, over_http
from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.general import GeneralPage
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.kept import Preferences
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.realtime import DaysRequest
from cortex.libs.schemas.views import DaysView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.keeping.local_time import this_mac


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
    start: Callable[[], None]
    quit: Callable[[], None]
    now: Callable[[], int] = this_moment


def main_window(shared: Shared) -> MainWindow:
    return MainWindow(today(shared), days(shared), settings(shared), shared.kept)


def today(shared: Shared) -> TodayPage:
    cortex, page = shared.cortex, TodayPage(shared.kept, calendar=this_mac, now=shared.now)
    page.goal_set.connect(cortex.set_goal)
    page.paused.connect(cortex.pause)
    page.picked.connect(cortex.pick_up)
    page.picked_for_tomorrow.connect(lambda row: cortex.pick_up((row,), tomorrow=True))
    page.start_wanted.connect(shared.start)
    page.quit_wanted.connect(shared.quit)
    cortex.standing.follow(lambda now: page.apply_running(now.running, *now.words))
    cortex.day.follow(page.apply_day)
    return page


def days(shared: Shared) -> DaysPage:
    cortex, page = shared.cortex, DaysPage(calendar=this_mac, now=shared.now)
    export = Export(cortex, shared.errands, this_mac, page)
    page.days_wanted.connect(cortex.ask_for_days)
    page.report_wanted.connect(cortex.ask_for_sessions)
    page.export_wanted.connect(export.save)
    page.start_wanted.connect(shared.start)
    export.done.connect(page.apply_export)
    cortex.standing.follow(lambda now: page.apply_running(now.running, *now.words))
    cortex.day.follow(page.apply_day)
    cortex.days.follow(page.apply_days)
    cortex.sessions.follow(lambda reply: page.apply_day_report(
        reply.day, None if reply.error else tuple(reply.sessions), reply.error or "",
        unreadable=reply.unreadable,
    ))
    return page


# -- Settings ---------------------------------------------------------------


def settings(shared: Shared) -> SettingsPage:
    pages: dict[str, QWidget] = {
        "general": general(shared),
        "interruptions": interruptions(shared),
        "programs": ProgramsPage(shared.programs),
        "claude": claude(shared),
        "privacy": privacy(shared),
        "diagnostics": diagnostics(shared),
    }
    page = SettingsPage(pages, shared.store)
    page.start_wanted.connect(shared.start)
    return page


def general(shared: Shared) -> GeneralPage:
    page = GeneralPage(shared.store)
    page.login_look_wanted.connect(lambda: page.apply_login(at_login.now()))
    page.login_wanted.connect(lambda on: page.apply_login(*at_login.wish(on)))
    page.login_items_wanted.connect(at_login.show_the_list)
    return page


def interruptions(shared: Shared) -> InterruptionsPage:
    cortex, page = shared.cortex, InterruptionsPage(shared.store, calendar=this_mac)

    def show(view: DaysView | None) -> None:
        if view is not None:
            page.apply_quiet(view.quiet)

    page.back.connect(lambda: cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, show))
    return page


def claude(shared: Shared) -> ClaudePage:
    cortex, page = shared.cortex, ClaudePage(shared.store, shared.keys, shared.kept, errands=shared.errands)
    page.readiness_wanted.connect(cortex.ask_whether_ready)
    page.cost_wanted.connect(cortex.ask_what_was_spent)
    page.key_changed.connect(lambda: cortex.change({"new_key": True}))
    cortex.readiness.follow(lambda now: page.apply_readiness(now.provider, now.ok, now.error or "", now.key or ""))
    cortex.spent.follow(lambda now: page.apply_spent(now.spent_usd, now.limit_usd, now.one_more_fits))

    def failed(operation: str, error: Exception) -> None:
        went = error.went if isinstance(error, over_http.Refused) else None
        page.apply_error({"operation": operation, "message": str(error), "went": went})

    def prepare(wished: dict[str, Any]) -> None:
        work = partial(over_http.prepare_request, shared.config, wished)
        shared.errands.run(page, work, page.apply_preview, partial(failed, "preview"))

    def send(prepared: str, phrase: str) -> None:
        work = partial(over_http.send_request, shared.config, prepared, phrase)
        shared.errands.run(page, work, page.apply_confirmation, partial(failed, "confirm"))

    def drop(prepared: str) -> None:
        work = partial(over_http.drop_request, shared.config, prepared)
        shared.errands.run(page, work, lambda _: None, partial(failed, "cancel"))

    page.preview_requested.connect(prepare)
    page.confirmation_requested.connect(send)
    page.cancellation_requested.connect(drop)
    return page


def privacy(shared: Shared) -> PrivacyPage:
    page = PrivacyPage(shared.store)

    def save(file: str) -> None:
        shared.errands.run(
            page, partial(over_http.save_copy, shared.config, file), lambda _: page.apply_copy(file),
            lambda error: page.apply_copy(file, over_http.why(error)),
        )

    def erase(everywhere: bool) -> None:
        shared.errands.run(
            page, partial(over_http.erase_everything, shared.config), page.apply_erased,
            lambda error: page.apply_erased((), over_http.why(error)),
        )

    def renew() -> None:
        shared.errands.run(
            page, partial(over_http.make_another_key, shared.config), lambda _: page.apply_new_key(),
            lambda error: page.apply_new_key(over_http.why(error)),
        )

    page.copy_wanted.connect(save)
    page.erase_wanted.connect(erase)
    page.new_key_wanted.connect(renew)
    page.apply_linked(False)
    return page


def diagnostics(shared: Shared) -> DiagnosticsPage:
    cortex = shared.cortex
    page = DiagnosticsPage(shared.store, calendar=this_mac, now=shared.now)
    page.watching.connect(cortex.watch)
    page.look_wanted.connect(lambda on: cortex.show_the_camera(on=on))
    page.camera_access_wanted.connect(elsewhere.show_camera_access)
    page.page_wanted.connect(elsewhere.show_page)
    page.log_wanted.connect(elsewhere.show_log)
    cortex.health.follow(page.apply_state)
    cortex.look.follow(page.apply_look)
    cortex.day.follow(lambda day: page.apply_quieted(day.quieted))
    return page


__all__ = ["Shared", "main_window"]
