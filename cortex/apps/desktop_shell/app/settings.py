"""The place "Settings": each of its pages, and what it is joined to."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app import at_login, elsewhere, over_http
from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.pages import Shared, say_when_it_is_seen
from cortex.apps.desktop_shell.app.presenter import NoAnswer, Presenter
from cortex.apps.desktop_shell.views.settings.camera import CameraPage
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.focus import FocusPage
from cortex.apps.desktop_shell.views.settings.general import GeneralPage
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.linking import Help, MacsPress
from cortex.apps.desktop_shell.views.settings.macs import MacsPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.libs.schemas.views import MacsView, WentView
from cortex.services.keeping.local_time import this_mac


def settings(shared: Shared) -> SettingsPage:
    page = SettingsPage({name: partial(build, shared) for name, build in _PAGES.items()}, shared.store)
    page.remedy_wanted.connect(shared.remedy)
    return page


def general(shared: Shared) -> GeneralPage:
    page = GeneralPage(shared.store, shared.kept)
    page.login_look_wanted.connect(lambda: page.apply_login(at_login.now()))
    page.login_wanted.connect(lambda on: page.apply_login(*at_login.wish(on)))
    page.login_items_wanted.connect(at_login.show_the_list)
    return page


def interruptions(shared: Shared) -> InterruptionsPage:
    cortex, page = shared.cortex, InterruptionsPage(shared.store, calendar=this_mac)
    page.speak_again.connect(cortex.speak_again)
    cortex.spoken.follow(page.apply_spoken)
    say_when_it_is_seen(shared, page, "interruptions")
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


def programs(shared: Shared) -> ProgramsPage:
    return ProgramsPage(shared.programs)


def focus(shared: Shared) -> FocusPage:
    cortex, page = shared.cortex, FocusPage(shared.store)
    page.said.connect(cortex.say_how_it_was)
    page.forget_wanted.connect(lambda: cortex.forget_focus(page.apply_forgotten))
    cortex.focus.follow(page.apply)
    say_when_it_is_seen(shared, page, "focus")
    return page


def camera(shared: Shared) -> CameraPage:
    cortex, page = shared.cortex, CameraPage(shared.store, calendar=this_mac, clock=shared.clock)
    page.look_wanted.connect(lambda on: cortex.show_the_camera(on=on))
    page.camera_access_wanted.connect(elsewhere.show_camera_access)
    cortex.camera.follow(page.apply)
    cortex.face.follow(page.apply_face)
    cortex.look.follow(page.apply_look)
    say_when_it_is_seen(shared, page, "camera")
    return page


def claude(shared: Shared) -> ClaudePage:
    cortex, page = shared.cortex, ClaudePage(shared.store, shared.keys, errands=shared.errands)

    def take_went(answer: WentView | NoAnswer) -> None:
        page.apply_went(answer if isinstance(answer, WentView) else None)

    page.look_wanted.connect(cortex.ask_about_claude)
    page.went_wanted.connect(lambda forget: cortex.ask_what_went(take_went, forget=forget))
    page.key_changed.connect(lambda: cortex.change({"new_key": True}))
    page.request.pressed.connect(cortex.press_request)
    cortex.claude.follow(page.apply)
    cortex.requests.follow(lambda view: None if view.about else page.apply_request(view))
    cortex.day.follow(lambda day: page.apply_others(day.hide_words))
    say_when_it_is_seen(shared, page.went, "went")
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
    page = DiagnosticsPage(shared.store, calendar=this_mac, clock=shared.clock)
    page.watching.connect(cortex.watch)
    page.page_wanted.connect(elsewhere.show_page)
    page.log_wanted.connect(elsewhere.show_log)
    page.licences_wanted.connect(elsewhere.show_licences)
    cortex.health.follow(page.apply_state)
    cortex.day.follow(lambda day: page.apply_quieted(day.quieted))
    _follow_macs(cortex, page.apply_macs)
    return page


_PAGES: Final[dict[str, Callable[[Shared], QWidget]]] = {
    "general": general, "interruptions": interruptions, "macs": macs, "programs": programs,
    "focus": focus, "camera": camera, "claude": claude, "privacy": privacy,
    "diagnostics": diagnostics,
}
"""By their names in ``views/settings/page.py``."""

__all__ = ["settings"]
