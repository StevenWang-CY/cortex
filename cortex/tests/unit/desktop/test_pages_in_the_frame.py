"""Browser and editor, Claude and Privacy where they belong: in the frame of Settings."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.scripts.desktop_scenes.claude import CHOSEN, NoKeys, answer, preview
from cortex.scripts.desktop_scenes.programs import NOT_THERE, AtOnce, OneMac, programs_on
from cortex.tests.support.desktop import (
    assert_all_named,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    assert_quiet,
    parts,
    pump,
    spoken,
)


class Settings:
    """The frame with the three pages, as whoever builds the app puts them together."""

    def __init__(self, size: tuple[int, int] = SettingsPage.SIZE) -> None:
        self.store = Store()
        self.store.hear({"settings": {"claude": True}})
        self.programs = programs_on(OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE}), press=["chrome"])
        self.claude = ClaudePage(
            self.store, NoKeys("direct"), {"may_go_to_claude": json.dumps(CHOSEN)}, errands=AtOnce()
        )
        self.privacy = PrivacyPage(self.store, where=lambda _, name: f"/somewhere/{name}")
        self.said: list[tuple[str, ...]] = []
        self.claude.cancellation_requested.connect(lambda name: self.said.append(("give back", name)))
        self.claude.confirmation_requested.connect(lambda name, _: self.said.append(("send", name)))
        self.frame = SettingsPage(
            {"programs": ProgramsPage(self.programs), "claude": self.claude, "privacy": self.privacy},
            self.store,
        )
        self.window = AppWindow("Test", size, (1, 1))
        Column(self.window).put(self.frame, takes_the_rest=True)
        self.window.resize(*size)
        self.window.show()
        self.window.activateWindow()
        pump()

    def reads(self) -> None:
        self.frame.open("claude")
        QTest.mouseClick(self.claude.look_at, Qt.MouseButton.LeftButton)
        self.claude.apply_preview(preview())
        pump()

    def sends(self) -> None:
        self.reads()
        self.claude.request.asking._came -= self.claude.request.asking.UNREAD_MS
        self.claude.request.acts.send.click()


# -- every state ------------------------------------------------------------


def steps_in_a_browser(here: Settings) -> None:
    here.frame.open("programs")


def programs_and_cortex_is_not_running(here: Settings) -> None:
    here.frame.open("programs")
    here.store.lose()


def a_key_and_a_sum(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.apply_readiness("direct", True)
    here.claude.apply_spent(1.6, 1.5, False)


def the_key_is_to_be_removed(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.key.remove.open()


def nobody_answers(here: Settings) -> None:
    here.frame.open("claude")
    here.claude._answer.lost.emit()


def claude_and_cortex_is_not_running(here: Settings) -> None:
    here.frame.open("claude")
    here.store.lose()


def choosing(here: Settings) -> None:
    here.reads()
    here.claude.request.acts.back.click()


def a_request(here: Settings) -> None:
    here.reads()


def an_answer(here: Settings) -> None:
    here.sends()
    here.claude.apply_confirmation(answer())


def it_went_and_came_to_nothing(here: Settings) -> None:
    here.sends()
    here.claude.apply_error({"operation": "confirm", "message": "invalid_response"})


def privacy_with_everything_at_once(here: Settings) -> None:
    page = here.privacy
    here.frame.open("privacy")
    page.apply_linked(True)
    page.apply_copy("/x/Cortex 2026-12-24 with a very long name that somebody has given it.json")
    page.apply_erased(["One tab in Chrome may stay open."] * 4)
    page.apply_new_key()
    page.kept_here.erase_all.open()


STATES = (
    steps_in_a_browser, programs_and_cortex_is_not_running, a_key_and_a_sum, the_key_is_to_be_removed,
    nobody_answers, claude_and_cortex_is_not_running, choosing, a_request, an_answer,
    it_went_and_came_to_nothing, privacy_with_everything_at_once,
)


@pytest.mark.parametrize("size", [SettingsPage.LEAST, SettingsPage.SIZE, (1500, 1000)])
@pytest.mark.parametrize("state", STATES, ids=lambda state: state.__name__)
def test_they_hold_in_the_frame_at_every_size(
    state: Callable[[Settings], None], size: tuple[int, int]
) -> None:
    here = Settings(size)
    state(here)
    pump(8)
    assert_nothing_clipped(here.window)
    assert_all_named(here.window)
    assert_order_follows_the_page(here.window)
    assert_quiet(here.window)


def test_a_request_is_taken_back_when_somebody_goes_to_another_place() -> None:
    here = Settings()
    here.reads()
    assert here.said == []
    here.frame.open("privacy")
    pump()
    assert here.said == [("give back", preview()["preview_id"])]
    here.frame.open("claude")
    pump()
    assert here.claude.leaf.isVisible() and not here.claude.request.isVisible()


def test_what_was_sent_is_still_told_to_whoever_comes_back() -> None:
    here = Settings()
    here.sends()
    here.frame.open("privacy")
    here.claude.apply_confirmation(answer())
    here.frame.open("claude")
    pump()
    assert here.claude.request.reading.first_line.text() == "Claude has answered."
    assert here.claude.request.isVisible() and here.said == [("send", preview()["preview_id"])]


def test_a_request_that_comes_takes_the_keyboard_from_nobody() -> None:
    here = Settings()
    here.frame.open("claude")
    here.claude.look_at.click()
    here.frame.places.setFocus()
    at = here.window.focusWidget()
    assert at is not None and here.frame.places.isAncestorOf(at)
    here.claude.apply_preview(preview())
    pump()
    assert here.claude.request.isVisible() and here.window.focusWidget() is at


def test_privacy_leads_to_where_a_request_is_made() -> None:
    here = Settings()
    here.frame.open("privacy")
    [there] = [part for part in parts(here.privacy) if spoken(part) == "Claude, Claude’s page"]
    QTest.mouseClick(there, Qt.MouseButton.LeftButton)
    assert here.frame.here == "claude"


def test_escape_goes_back_through_the_pages_and_only_then_out_of_the_window() -> None:
    here = Settings()
    here.reads()
    seen = []
    for _ in range(3):
        QTest.keyClick(here.window.focusWidget() or here.claude.request, Qt.Key.Key_Escape)
        pump()
        seen.append((here.claude.request.asking.phase, here.claude.request.is_open, here.window.isVisible()))
    assert seen == [("choosing", True, True), ("choosing", False, True), ("choosing", False, False)]
