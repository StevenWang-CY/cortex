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
from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.general import GeneralPage
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.kept import Preferences
from cortex.apps.desktop_shell.views.settings.linking import Help, MacsPress
from cortex.apps.desktop_shell.views.settings.macs import MacsPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.realtime import DaysRequest, PageName
from cortex.libs.schemas.views import DaysView, FindingAct, MacsView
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
    _say_when_it_is_seen(shared, page, "today")
    return page


def days(shared: Shared) -> DaysPage:
    cortex, page = shared.cortex, DaysPage(calendar=this_mac, now=shared.now)
    export = Export(cortex, shared.errands, this_mac, page)
    page.days_wanted.connect(cortex.ask_for_days)
    page.finding_pressed.connect(cortex.act_on_finding)
    page.report_wanted.connect(cortex.ask_for_sessions)
    page.export_wanted.connect(export.save)
    page.start_wanted.connect(shared.start)
    export.done.connect(page.apply_export)
    cortex.standing.follow(lambda now: page.apply_running(now.running, *now.words))
    cortex.day.follow(page.apply_day)
    cortex.days.follow(page.apply_days)
    cortex.sessions.follow(lambda reply: page.apply_day_report(
        reply.day, None if reply.error else tuple(reply.sessions), reply.error or "",
        unreadable=reply.unreadable, elsewhere=tuple(reply.elsewhere),
    ))
    _say_when_it_is_seen(shared, page, "days")
    return page


def _say_when_it_is_seen(shared: Shared, page: QWidget, name: PageName) -> None:
    """Cortex looks more often whether others can see it too. When it was started again it knows
    nothing of it any more."""

    cortex, seen = shared.cortex, Seen(page)
    seen.changed.connect(lambda now: cortex.watch_page(name, on=now))

    def begins_again(standing: Standing) -> None:
        if standing.running == "running" and seen.now:
            cortex.watch_page(name, on=True)

    cortex.standing.follow(begins_again)


# -- Settings ---------------------------------------------------------------


def settings(shared: Shared) -> SettingsPage:
    pages: dict[str, QWidget] = {
        "general": general(shared),
        "interruptions": interruptions(shared),
        "macs": macs(shared),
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

    def look() -> None:
        cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, show)

    def let_go(act: FindingAct) -> None:
        cortex.act_on_finding(act)
        look()

    page.back.connect(look)
    page.let_go.connect(let_go)
    return page


def macs(shared: Shared) -> MacsPage:
    page = MacsPage(shared.store, calendar=this_mac)

    def press(what: MacsPress) -> None:
        if what == Help("check_clock"):
            elsewhere.show_the_clock()
            return
        shared.errands.run(
            page, partial(over_http.press_about_macs, shared.config, what), lambda _: None,
            lambda error: page.refuse(over_http.why(error), what),
        )

    page.pressed.connect(press)
    page.page_wanted.connect(elsewhere.show_page)
    _follow_macs(shared.cortex, page.apply)
    return page


def _follow_macs(cortex: Presenter, apply: Callable[..., None]) -> None:
    """A page ignores a document that is older than the one it has. A Cortex that has just begun
    may count from anywhere, so the first of its documents holds in any case."""

    first = True

    def stand(now: Standing) -> None:
        nonlocal first
        first = first or now.running != "running"

    def show(view: MacsView) -> None:
        nonlocal first
        apply(view, anew=first)
        first = False

    cortex.standing.follow(stand)
    cortex.macs.follow(show)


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
            page, partial(over_http.erase_everything, shared.config, everywhere=everywhere),
            page.apply_erased,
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
    shared.cortex.macs.follow(lambda view: page.apply_linked(len(view.macs) > 1))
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
    _follow_macs(cortex, page.apply_macs)
    return page


__all__ = ["Shared", "main_window"]
