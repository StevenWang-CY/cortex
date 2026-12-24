"""Browser and editor, Claude and Privacy where they belong: in the frame of Settings."""

from __future__ import annotations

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
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.claude import NoKeys, request, stands, went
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
        self.claude = ClaudePage(self.store, NoKeys("direct"), errands=AtOnce())
        self.privacy = PrivacyPage(self.store, where=lambda _, name: f"/somewhere/{name}")
        self.said: list[str] = []
        """What was pressed about a request."""
        self.claude.request.pressed.connect(lambda act: self.said.append(act.act))
        self.frame = SettingsPage(
            {
                "programs": lambda: ProgramsPage(self.programs), "claude": lambda: self.claude,
                "privacy": lambda: self.privacy,
            },
            self.store,
        )
        self.window = AppWindow("Test", size, (1, 1))
        Column(self.window).put(self.frame, takes_the_rest=True)
        self.window.resize(*size)
        self.window.show()
        self.window.activateWindow()
        pump()

    def tell(self, state: str) -> None:
        self.claude.apply_request(request(state))
        pump()

    def reads(self) -> None:
        self.frame.open("claude")
        pump()
        QTest.mouseClick(self.claude.what_goes.example, Qt.MouseButton.LeftButton)
        self.tell("an example with the code")


# -- every state ------------------------------------------------------------


def steps_in_a_browser(here: Settings) -> None:
    here.frame.open("programs")


def programs_and_cortex_is_not_running(here: Settings) -> None:
    here.frame.open("programs")
    here.store.lose(STOPPED)


def a_key_and_a_sum(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.apply(stands("at the limit"))


def a_key_that_nobody_takes(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.apply(stands("the key is not taken for days"))


def the_key_is_to_be_removed(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.key.remove.open()


def nobody_answers(here: Settings) -> None:
    here.frame.open("claude")
    here.claude._answer.lost.emit()


def claude_and_cortex_is_not_running(here: Settings) -> None:
    here.frame.open("claude")
    here.store.lose(STOPPED)


def what_went(here: Settings) -> None:
    here.frame.open("claude")
    here.claude.apply_went(went("a week"))
    here.claude.what_goes.read.click()
    for entry in here.claude.went.rows:
        entry.open.click()


def an_example(here: Settings) -> None:
    here.reads()


def an_example_too_late(here: Settings) -> None:
    here.reads()
    here.claude.request.close_request()
    here.claude.what_goes.example.click()
    here.claude.request.apply(request("an example, too late").model_copy(update={"rev": 2}))


def privacy_with_everything_at_once(here: Settings) -> None:
    page = here.privacy
    here.frame.open("privacy")
    page.apply_linked(True)
    page.apply_copy("/x/Cortex 2026-12-24 with a very long name that somebody has given it.json")
    page.apply_erased(["One tab in Chrome may stay open."] * 4)
    page.apply_new_key()
    page.kept_here.erase_all.open()


STATES = (
    steps_in_a_browser, programs_and_cortex_is_not_running, a_key_and_a_sum, a_key_that_nobody_takes,
    the_key_is_to_be_removed, nobody_answers, claude_and_cortex_is_not_running, what_went, an_example,
    an_example_too_late, privacy_with_everything_at_once,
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


def test_an_example_is_put_away_when_somebody_goes_to_another_place() -> None:
    here = Settings()
    here.reads()
    assert here.said == ["show"]
    here.frame.open("privacy")
    pump()
    assert here.said == ["show", "close"]
    here.frame.open("claude")
    pump()
    assert here.claude.leaf.isVisible() and not here.claude.request.isVisible()


def test_an_example_that_comes_takes_the_keyboard_from_nobody() -> None:
    here = Settings()
    here.frame.open("claude")
    here.claude.what_goes.example.click()
    here.frame.places.setFocus()
    at = here.window.focusWidget()
    assert at is not None and here.frame.places.isAncestorOf(at)
    here.tell("an example")
    assert here.claude.request.isVisible() and here.window.focusWidget() is at


def test_privacy_leads_to_where_somebody_can_read_what_went() -> None:
    here = Settings()
    here.frame.open("privacy")
    [there] = [part for part in parts(here.privacy) if spoken(part) == "Claude, Claude’s page"]
    QTest.mouseClick(there, Qt.MouseButton.LeftButton)
    assert here.frame.here == "claude"


def test_escape_goes_back_through_the_pages_and_never_out_of_the_window() -> None:
    here = Settings()
    here.reads()
    seen = []
    for _ in range(2):
        QTest.keyClick(here.window.focusWidget() or here.claude.request, Qt.Key.Key_Escape)
        pump()
        seen.append((here.claude.request.is_open, here.window.isVisible()))
    assert seen == [(False, True), (False, True)]
