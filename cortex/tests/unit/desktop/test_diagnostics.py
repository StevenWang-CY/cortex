"""Diagnostics: only what is so is said, only while somebody looks, and only a press opens the camera."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QDesktopServices, QGuiApplication, QHideEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app import elsewhere as other_programs
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings import look_now
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.diagnostics_parts import Events
from cortex.apps.desktop_shell.views.settings.health import FORM, System
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.realtime import LookView, Measured, StateUpdatePayload
from cortex.libs.schemas.views import MacsView, Quieted
from cortex.scripts.desktop_scenes import STOPPED, documents
from cortex.scripts.desktop_scenes.settings import AT, HAPPENED, calendar, framed, told
from cortex.services import looking
from cortex.services.diagnostics import EVERY
from cortex.tests.support.desktop import (
    Painted,
    counted,
    highlights,
    main_buttons,
    place,
    pump,
    shown,
    until,
)
from cortex.tests.support.settings import Glass, button, control_of, dialling, frame_of, row_of

SYSTEM = System("0.7.0", "15.6", "arm64")
PAUSED = Quieted(kind="pause", title="Paused until 16:32", detail="Nothing is measured or suggested.")
QUIET = Quieted(kind="quiet", title="No suggestions until 16:32")
DAY_MS = 86_400_000
WELL = told("chrome", "vscode")


def macs(state: str, /, **changes: Any) -> MacsView:
    return MacsView.model_validate({**documents("macs")[state], **changes})


# -- only while somebody can see it -----------------------------------------


def test_a_part_is_seen_when_its_window_is(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, part = Glass(monkeypatch), QWidget()
    seen, heard = Seen(part), list[bool]()
    seen.changed.connect(heard.append)
    window = shown(part)
    assert heard == [True]
    part.hide()
    pump()
    part.show()
    pump()
    assert heard == [True, False, True]
    glass.cover(window, True)
    assert heard[-1] is False, "another window lies over it, or it is on another desktop"
    glass.cover(window, False)
    window.close()
    pump()
    assert heard == [True, False, True, False, True, False]


class Page:
    """Diagnostics in the frame, and everything it asks for."""

    def __init__(self, link: str = "", **settings: Any) -> None:
        self.store = Store()
        self.store.hear({"settings": settings})
        self.now = AT
        self.page = DiagnosticsPage(self.store, calendar=calendar, system=SYSTEM, clock=lambda: self.now)
        self.asked: list[bool] = []
        self.looks: list[bool] = []
        self.access: list[bool] = []
        self.pages: list[str] = []
        self.remedies: list[str] = []
        self.page.watching.connect(self.asked.append)
        self.page.look_wanted.connect(self.looks.append)
        self.page.camera_access_wanted.connect(lambda: self.access.append(True))
        self.page.page_wanted.connect(self.pages.append)
        if link:
            self.page.apply_macs(macs(link))
        self.window: AppWindow = framed("diagnostics", self.page, self.store)
        self.frame = frame_of(self.window)
        self.frame.remedy_wanted.connect(self.remedies.append)
        self.window.show()
        self.window.activateWindow()
        pump()

    def hear(self, update: StateUpdatePayload = WELL) -> None:
        self.page.apply_state(update)
        pump()

    def look(self, view: LookView | None = None) -> None:
        """Somebody presses, and Cortex says this."""

        self.page.look.button.click()
        if view is not None:
            self.page.apply_look(view)

    def ten_seconds_pass(self) -> None:
        """Without a word from Cortex, and without waiting for them here."""

        late = self.page._late
        assert late.isActive() and late.interval() == 10_000
        late.stop()
        late.timeout.emit()

    @property
    def line(self) -> str:
        return self.page.first_line.text()

    @property
    def timers(self) -> list[QTimer]:
        return [timer for timer in self.page.findChildren(QTimer) if timer.isActive()]

    def sections(self) -> list[str]:
        return [heading for heading in (
            "What it needs", "Pulse and breathing, from the camera", "What happened", "If something is wrong",
        ) if any(one.isVisible() for one in self.page.findChildren(QWidget) if one.accessibleName() == heading)]


def test_cortex_is_asked_only_while_the_page_is_open() -> None:
    page = Page()
    assert page.asked == [True]
    page.frame.open("general")
    pump()
    assert page.asked == [True, False]
    page.hear()
    assert page.line == "One moment.", "what comes late is dropped"
    page.frame.open("diagnostics")
    pump()
    page.window.close()
    pump()
    assert page.asked == [True, False, True, False]


def test_a_cortex_that_has_just_started_is_told_that_somebody_looks() -> None:
    page = Page()
    page.hear()
    page.store.lose(STOPPED)
    pump()
    page.store.change("look_if_there", True)
    assert page.line == "Cortex has stopped." and page.asked == [True]
    page.store.hear({"settings": {}})
    pump()
    assert page.asked == [True, True] and page.line == "One moment."
    needs = page.page.needs
    assert needs.isVisible() and needs.stored.help.text() == needs.programs.help.text() == "One moment."


def test_a_window_that_was_never_open_asks_for_nothing() -> None:
    asked: list[bool] = []
    page = DiagnosticsPage(Store(), calendar=calendar, system=SYSTEM)
    page.watching.connect(asked.append)
    page.apply_state(WELL)
    pump()
    assert not asked and page.first_line.text() == "One moment."


def test_a_window_that_is_gone_hears_no_settings_any_more() -> None:
    page = Page()
    store = page.store
    page.window.deleteLater()
    pump()
    store.hear({"settings": {"suggestions": False}})
    store.lose(STOPPED)


def test_whoever_looks_away_for_a_moment_finds_it_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(text, "say", lambda part, words: heard.append(words))
    glass, page = Glass(monkeypatch), Page()
    page.hear()
    for _ in range(3):
        glass.cover(page.window, True)
        assert page.line == "Everything works." and page.timers == []
        glass.cover(page.window, False)
        assert page.line == "Everything works."
        page.hear()
    assert heard == ["Everything works."], "and who listens is told once, not each time a window covers this one"
    assert page.asked == [True, False] * 3 + [True]


def test_what_is_older_than_ten_seconds_says_nothing_about_now(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    page.hear()
    glass.cover(page.window, True)
    page.now += 10_001
    glass.cover(page.window, False)
    assert page.line == "One moment."


def test_after_ten_seconds_without_a_word_nothing_is_claimed(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(text, "say", lambda part, words: heard.append(words))
    page = Page(link="linked")
    page.hear(told("chrome", happened=HAPPENED))
    assert page.line == "Everything works." and len(page.sections()) == 4
    page.ten_seconds_pass()
    assert page.line == heard[-1] == "Cortex does not answer.", "that is news also to those who listen"
    assert page.sections() == ["If something is wrong"], "no Macs, no camera, and nothing else that nobody can tell"
    page.page.apply_quieted(None)
    assert page.line == "Cortex does not answer.", "that nothing is paused is no answer to this"
    page.hear()
    assert page.line == "Everything works." and page.page.needs.isVisible()
    assert page.page.needs.programs.help.text() == "Chrome and the editor are connected."


def test_ten_seconds_are_twice_as_long_as_cortex_is_ever_silent() -> None:
    page = Page()
    assert page.page._late.interval() == 2 * 1000 * EVERY == 10_000


def test_every_message_begins_the_wait_anew(monkeypatch: pytest.MonkeyPatch) -> None:
    page, began = Page(), list[bool]()
    real = page.page._begin_to_wait
    monkeypatch.setattr(page.page, "_begin_to_wait", lambda: (began.append(True), real()))
    for turn in range(3):
        page.page._late.stop()
        page.hear()
        assert page.page._late.isActive() and len(began) == turn + 1


def test_nobody_is_said_to_be_silent_who_was_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    page.hear()
    glass.cover(page.window, True)
    assert not page.timers and page.asked == [True, False]
    glass.cover(page.window, False)
    page.ten_seconds_pass()
    assert page.line == "Cortex does not answer.", "now it was"


def test_a_pause_is_no_silence() -> None:
    page = Page()
    page.page.apply_quieted(PAUSED)
    page.ten_seconds_pass()
    assert page.line == "Paused until 16:32." and not highlights(page.window)


@pytest.mark.parametrize(("settings", "quieted", "about"), [
    ({}, QUIET, "No suggestions until 16:32."),
    ({"suggestions": False}, None, "Cortex says nothing by itself."),
    ({"reasons_off": ["same error", "hard problem", "adrift", "scattered"]}, None, "Cortex has nothing to speak about."),
    ({"reasons_off": ["same error"]}, None, ""),
])
def test_whoever_wonders_why_cortex_is_so_quiet_is_told(
    settings: dict[str, Any], quieted: Quieted | None, about: str
) -> None:
    page = Page(**settings)
    page.page.apply_quieted(quieted)
    page.hear()
    assert (page.line, page.page.about.text()) == ("Everything works.", about)
    assert page.page.needs.isVisible() and page.page.look.isVisible(), "it measures as ever"


def test_somebody_who_changes_a_setting_does_not_have_to_wait_again() -> None:
    page = Page()
    page.hear()
    control_of(page.page, "Write more into the log").click()
    page.store.hear({"settings": {"verbose": True}})
    assert page.line == "Everything works." and page.asked == [True]


def test_a_message_that_brings_nothing_new_draws_nothing() -> None:
    page = Page()
    page.hear(told("chrome", happened=HAPPENED))
    pump(10)
    around = Painted(page.page)
    with counted() as count:
        page.hear(told("chrome", happened=HAPPENED))
    assert not around.boxes and count.paints == 0 and count.layouts == 0, count.who


# -- what helps -------------------------------------------------------------


@pytest.mark.parametrize(("link", "update", "words", "place_"), [
    ("out of touch", WELL, "Go to Your Macs", "macs"), ("a copy", WELL, "Go to Your Macs", "macs"),
    ("alone", told(), "Go to Browser and editor", "programs"),
])
def test_what_is_wrong_has_a_way_to_the_page_that_helps(
    link: str, update: StateUpdatePayload, words: str, place_: str
) -> None:
    page = Page(link=link)
    page.hear(update)
    button(page.page, words).click()
    pump()
    assert page.frame.here == place_


def test_a_cortex_that_is_not_running_can_be_started_from_here() -> None:
    page = Page(link="linked")
    page.hear(told("chrome", happened=HAPPENED))
    page.store.lose(STOPPED)
    pump()
    start = button(page.page, "Start Cortex")
    assert page.line == "Cortex has stopped." and page.sections() == ["If something is wrong"]
    start.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(start, Qt.Key.Key_Return)
    assert page.remedies == ["start"]
    page.store.lose(STARTING)
    pump()
    assert page.line == "Starting Cortex." and not start.isVisible()
    assert page.window.focusWidget() is page.page.first_line, "not whatever comes next"


@pytest.mark.parametrize("quieted", [None, PAUSED])
def test_where_nothing_is_wrong_there_is_nothing_to_press_about_it(quieted: Quieted | None) -> None:
    page = Page(link="linked")
    page.page.apply_quieted(quieted)
    page.hear()
    assert not page.page.help.isVisible()


# -- what it needs ----------------------------------------------------------


def test_the_macs_are_there_only_if_there_is_a_link_or_a_trouble() -> None:
    page = Page(link="alone")
    page.hear()
    assert not page.page.needs.macs.isVisible()
    page.page.apply_macs(macs("linked", rev=2))
    assert row_of(page.page, "Your Macs").help.text() == "MacBook Pro and Mac Studio are linked."
    page.page.apply_macs(macs("a copy", rev=3))
    assert page.page.needs.macs.help.text() == "This Mac is a copy."


def test_nothing_changes_while_cortex_dials_again() -> None:
    page = Page(link="out of touch")
    page.hear()
    pump(10)
    around = Painted(page.page)
    with counted() as count:
        page.page.apply_macs(dialling("out of touch"))
        page.page.apply_macs(macs("out of touch"))
        pump()
    assert page.line == "Cortex can’t reach Mac Studio."
    assert not around.boxes and count.layouts == 0, count.who


def test_an_older_document_changes_nothing() -> None:
    page = Page()
    page.hear()
    page.page.apply_macs(macs("linked", rev=9))
    page.page.apply_macs(macs("out of touch", rev=3))
    assert page.line == "Everything works."
    page.page.apply_macs(macs("out of touch", rev=3), anew=True)
    assert page.line == "Cortex can’t reach Mac Studio."


# -- what happened ----------------------------------------------------------


def events(page: Page) -> list[tuple[str, str]]:
    return [(row.when.text(), row.title.text()) for row in page.page.events.rows if row.isVisible()]


def test_what_happened_comes_from_cortex_and_has_its_day() -> None:
    page = Page()
    page.hear()
    assert not page.page.events.isVisible(), "until Cortex tells of something"
    page.hear(told("chrome", happened=HAPPENED))
    assert events(page) == [
        ("15:28", "Chrome connected."),
        ("15:24", "The camera was open for 60 seconds, because you asked for a look."),
        ("13:58", "VS Code disconnected."),
        ("yesterday at 19:28", "Cortex started."),
    ]


def test_this_page_makes_up_no_events_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page(link="linked")
    page.hear(told("chrome", "vscode", happened=HAPPENED[-1:]))
    glass.cover(page.window, True)
    page.page.apply_macs(macs("inviting", rev=5))
    page.page.apply_macs(macs("out of touch", rev=6))
    page.now += 3_600_000
    glass.cover(page.window, False)
    page.hear(told("chrome", happened=HAPPENED[-1:]))
    page.store.lose(STOPPED)
    page.store.hear({"settings": {}})
    page.hear(told("chrome", happened=HAPPENED[-1:]))
    assert events(page) == [("yesterday at 19:28", "Cortex started.")]


def test_the_last_eight_are_there_and_stay_where_they_are() -> None:
    page = Page()
    page.hear(told("chrome", happened=HAPPENED))
    rows = [*page.page.events.rows]
    page.now += 60_000
    page.hear(told("chrome", happened=[(-60_000, "Chrome disconnected."), *HAPPENED]))
    assert page.page.events.rows[1:] == rows and events(page)[0] == ("15:29", "Chrome disconnected.")
    page.hear(told("chrome", happened=[(minute * 60_000, f"event {minute}") for minute in range(60)]))
    assert [words for _, words in events(page)] == [f"event {at}" for at in range(Events.MOST)] and Events.MOST == 8
    pump()
    assert len(page.page.events.findChildren(type(rows[0]))) == Events.MOST, "nothing older stays behind them"


def test_the_day_is_named_as_soon_as_it_is_not_today() -> None:
    page = Page()
    page.hear(told("chrome", happened=HAPPENED[:1]))
    page.now += DAY_MS
    page.hear(told("chrome", happened=[(0, "Chrome connected.")]))
    assert events(page) == [("yesterday at 15:28", "Chrome connected.")]


def test_the_same_thing_can_happen_twice_at_once() -> None:
    page = Page()
    twice = [(0, "Chrome disconnected."), (0, "Chrome disconnected.")]
    page.hear(told("chrome", happened=twice))
    page.hear(told("chrome", happened=[*twice, *HAPPENED]))
    assert [words for _, words in events(page)][:3] == ["Chrome disconnected."] * 2 + ["Chrome connected."]
    page.hear(told("chrome", happened=twice))
    pump()
    assert len(events(page)) == len(page.page.events.findChildren(type(page.page.events.rows[0]))) == 2


# -- a minute with the camera, on the page ----------------------------------

OPEN = LookView(until=AT + looking.LOOK_MS)
WHOLE = f"{looking.LOOK_MS // 1000} seconds left"
READ = LookView(
    at=AT, pulse=Measured(value=71.6, sure=0.97, witnessed=True), breathing=Measured(why="you moved")
)
BY_MACOS = LookView(refused="macOS doesn’t let Cortex use the camera", by_macos=True)


def values(page: Page) -> tuple[str, str] | None:
    """The two numbers beside their names, if they are there to see."""

    part = page.page.look
    if not part.values.isVisible():
        return None
    assert part.pulse.isVisible() and part.breathing.isVisible()
    return part.pulse.text(), part.breathing.text()


def test_only_a_press_opens_the_camera() -> None:
    page = Page()
    page.hear()
    page.frame.open("general")
    page.frame.open("diagnostics")
    pump()
    assert not page.looks
    page.look()
    assert page.looks == [True]


def test_a_look_is_asked_for_counted_down_and_told() -> None:
    page = Page()
    part = page.page.look
    page.look()
    assert (part.when.text(), part.button.words) == ("Opening the camera…", "Stop")
    page.page.apply_look(OPEN)
    assert (part.when.text(), part.button.words) == (WHOLE, "Stop")
    assert part.button.isVisible() and part.when.isVisible()
    page.now = OPEN.until - 41_500
    part.show_now()
    assert part.when.text() == "42 seconds left"
    page.now = OPEN.until
    part.show_now()
    assert part.when.text() == "One moment."
    page.page.apply_look(READ)
    assert values(page) == ("72 a minute, sure", "could not be read: you moved")
    assert part.button.words == "Look for a minute" and part.when.text() == "Read at 15:28. None of it is medical."
    assert page.looks == [True], "it ends by itself"


def test_the_seconds_go_by_themselves_while_somebody_can_see_them(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    part = page.page.look
    page.look(LookView(until=AT + 3_000))
    assert part._second.interval() == 1000
    page.page.apply_look(LookView(until=AT + 3_010))
    assert part.when.text() == "4 seconds left" and part._second.interval() == 10, "when it is one less"
    page.now += 20
    until(lambda: part.when.text() == "3 seconds left")
    glass.cover(page.window, True)
    page.now += 1_000
    part.show_now()
    until(lambda: not part._second.isActive())
    assert part.going and not page.timers, "it goes on, and nobody counts"
    glass.cover(page.window, False)
    assert part.when.text() == "2 seconds left" and part._second.isActive()


@pytest.mark.parametrize("stage", ["opening", "open"])
def test_somebody_can_stop_it_at_any_moment(stage: str) -> None:
    page = Page()
    part = page.page.look
    page.look(READ)
    page.look(OPEN if stage == "open" else None)
    assert values(page) is None, "old numbers do not stand beside a new look"
    part.button.click()
    assert page.looks == [True, True, False]
    assert values(page) == ("72 a minute, sure", "could not be read: you moved"), "the last one counts again"
    assert part.button.words == "Look for a minute" and not part.trouble.isVisible()
    page.page.apply_look(LookView())
    assert values(page) is not None and not part.trouble.isVisible()


def elsewhere(page: Page, where: str) -> None:
    if where == "another page":
        page.frame.open("general")
    elif where == "the window is closed":
        page.window.close()
    elif where == "a pause":
        page.page.apply_quieted(PAUSED)
    elif where == "Cortex stops":
        page.store.lose(STOPPED)
    elif where == "Cortex is silent":
        page.page._fall_silent()
    else:
        page.page.look.button.click()
    pump()


WAYS = ["another page", "the window is closed", "a pause", "Cortex stops", "Cortex is silent", "it is stopped"]


@pytest.mark.parametrize("where", WAYS)
def test_whoever_goes_elsewhere_has_let_go_of_the_camera(where: str) -> None:
    page = Page()
    page.look(OPEN)
    elsewhere(page, where)
    assert page.looks == [True, False] and not page.page.look.going


@pytest.mark.parametrize("where", WAYS)
def test_a_camera_that_opens_for_nobody_is_let_go_again(where: str) -> None:
    page = Page()
    page.look()
    elsewhere(page, where)
    page.page.apply_look(OPEN)
    pump()
    part = page.page.look
    assert page.looks == [True, False, False] and not part.going
    assert not part._second.isActive() and "left" not in part.when.text()
    page.page.apply_look(READ)
    assert values(page) is None, "and what it saw is told to nobody"


def test_whoever_changes_their_mind_twice_gets_a_look() -> None:
    page = Page()
    page.look()
    elsewhere(page, "it is stopped")
    page.look()
    page.page.apply_look(LookView())  # The end of the first one.
    page.page.apply_look(OPEN)
    assert page.page.look.going and page.looks == [True, False, True]


def test_a_key_that_is_pressed_twice_does_not_stop_what_it_has_begun(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.05)
    page = Page()
    at = page.page.look.button
    at.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(at, Qt.Key.Key_Return)
    assert page.looks == [True] and page.page.look.going
    since = time.monotonic()
    until(lambda: time.monotonic() - since > 0.2)
    QTest.keyClick(at, Qt.Key.Key_Return)
    assert page.looks == [True, False], "a moment later it does"


def test_whoever_puts_the_window_aside_may_come_back(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    page.look(OPEN)
    glass.cover(page.window, True)
    aside = QHideEvent()
    # macOS hides a window that goes into the Dock, and Qt passes that on as not its own doing.
    monkeypatch.setattr(QHideEvent, "spontaneous", lambda event: True)
    page.page.look.hideEvent(aside)
    assert page.looks == [True] and page.page.look.going


def test_what_the_camera_told_is_gone_the_next_day() -> None:
    page = Page()
    page.look(READ)
    page.now += DAY_MS
    page.hear()
    assert values(page) is None and page.page.look.when.text() == ""


def test_a_look_that_saw_nothing_does_not_claim_to_have_read() -> None:
    page = Page()
    page.look(LookView(at=AT, pulse=Measured(why="too dark"), breathing=Measured(why="no face")))
    assert page.page.look.when.text() == "Tried at 15:28"
    assert values(page) == (
        "could not be read: it was too dark", "could not be read: your face was not in the picture"
    )


def test_why_the_camera_stays_closed_is_said_with_a_way_out_if_there_is_one() -> None:
    page = Page()
    trouble = page.page.look.trouble
    page.look(LookView(refused="you are on a call"))
    assert trouble.text.text() == "Not now. You are on a call."
    assert not trouble.button.isVisible() and page.page.look.button.words == "Look for a minute"
    page.look(BY_MACOS)
    assert trouble.text.text() == "Not now. macOS doesn’t let Cortex use the camera."
    button(page.page, "Open System Settings").click()
    assert page.access == [True]
    page.look()
    assert not trouble.isVisible(), "what was wrong the last time says nothing about this time"


def test_whoever_has_been_to_system_settings_is_not_told_what_was_so_before() -> None:
    page = Page()
    trouble = page.page.look.trouble
    page.look(BY_MACOS)
    page.page.back.emit()
    assert trouble.isVisible(), "macOS has just asked, and this window comes to the front again"
    trouble.button.click()
    page.page.back.emit()
    assert not trouble.isVisible()


def test_what_was_refused_is_not_there_any_more_when_somebody_comes_back() -> None:
    page = Page()
    page.look(LookView(refused="you are on a call"))
    page.frame.open("general")
    page.frame.open("diagnostics")
    pump()
    assert not page.page.look.trouble.isVisible()


@pytest.fixture
def impatient(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(look_now, "_PATIENCE_MS", 30)
    yield


@pytest.mark.usefixtures("impatient")
def test_while_macos_asks_somebody_can_wait_or_let_go() -> None:
    page = Page()
    part = page.page.look
    page.look()
    until(part.trouble.isVisible)
    assert "allow it there" in part.trouble.text.text()
    assert part.button.words == "Stop" and part.going and page.looks == [True]
    page.page.apply_look(OPEN)
    assert not part.trouble.isVisible() and part.when.text() == WHOLE


@pytest.mark.usefixtures("impatient")
def test_once_the_camera_has_opened_nobody_waits_for_that() -> None:
    page = Page()
    page.look(OPEN)
    since = time.monotonic()
    until(lambda: time.monotonic() - since > 0.1)
    assert page.page.look.going and not page.page.look.trouble.isVisible()


@pytest.mark.usefixtures("impatient")
def test_a_look_that_nobody_tells_about_ends_and_lets_go_of_the_camera() -> None:
    page = Page()
    part = page.page.look
    page.look(LookView(until=AT + 1_000))
    page.now += 1_000
    part.show_now()
    until(part.trouble.isVisible)
    assert part.trouble.text.text().startswith("Cortex has not said") and not part.going
    assert page.looks == [True, False]


@pytest.mark.parametrize(("there", "no_camera"), [
    ("a pause", lambda page: page.page.apply_quieted(PAUSED)), ("no Cortex", lambda page: page.store.lose(STOPPED)),
    ("no answer", lambda page: page.page._fall_silent()),
])
def test_while_cortex_rests_there_is_no_camera_to_ask_for(there: str, no_camera: Callable[[Page], None]) -> None:
    page = Page()
    page.hear()
    assert page.page.look.isVisible()
    no_camera(page)
    assert not page.page.look.isVisible(), there
    page.page.apply_quieted(None)
    page.store.hear({"settings": {}})
    page.hear()
    assert page.page.look.isVisible()


def test_whoever_cannot_see_it_hears_that_it_begins_and_what_came_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(look_now, "say", lambda part, words: heard.append(words))
    glass, page = Glass(monkeypatch), Page()
    page.look(OPEN)
    page.page.apply_look(READ)
    assert heard == [
        "Opening the camera…", WHOLE,
        "Pulse 72 a minute, sure. Breathing could not be read: you moved.",
    ]
    page.look(OPEN)
    glass.cover(page.window, True)
    del heard[:]
    page.page.apply_look(READ)
    assert heard == [], "somebody is at work in another window"


# -- reporting --------------------------------------------------------------


def written(page: Page) -> str:
    return "\n".join(piece.text() for piece in page.page.report.facts.pieces)


def test_a_report_is_read_before_it_goes_onto_the_clipboard() -> None:
    page = Page()
    page.hear(told("chrome", happened=HAPPENED[:1]))
    QGuiApplication.clipboard().setText("what was there")
    part = page.page.report
    assert not part.facts.isVisible() and not part.send.isVisible()
    button(page.page, "Report a problem").click()
    pump()
    words = written(page)
    assert part.facts.isVisible() and words.endswith("22 Dec 15:28 Chrome connected.")
    assert part.send.isVisible() and part.leave.isVisible() and not part.begin.isVisible()
    page.hear(told())
    assert written(page) == words, "nobody can read what changes"
    assert QGuiApplication.clipboard().text() == "what was there" and not page.pages
    button(page.page, "Open the form").click()
    assert page.pages == [FORM] and QGuiApplication.clipboard().text() == words
    assert not part.facts.isVisible() and part.begin.isVisible()
    assert part.sent.isVisible() and part.sent.text() == "It is on the clipboard. Paste it into the form."


def test_that_it_is_on_the_clipboard_is_said_only_as_long_as_it_matters() -> None:
    page = Page()
    part = page.page.report
    for ends in (lambda: button(page.page, "Report a problem").click(), lambda: page.frame.open("general")):
        page.frame.open("diagnostics")
        part.open(True)
        part.send.click()
        assert part.sent.text()
        ends()
        assert part.sent.text() == ""


def test_whoever_comes_back_does_not_find_a_report_from_before() -> None:
    page = Page()
    page.hear(told("chrome"))
    button(page.page, "Report a problem").click()
    page.frame.open("general")
    page.frame.open("diagnostics")
    pump()
    page.hear(told("edge"))
    assert not page.page.report.facts.isVisible()
    button(page.page, "Report a problem").click()
    assert "connected: edge" in written(page)


def test_the_keyboard_goes_along_when_the_buttons_change() -> None:
    page = Page()
    part = page.page.report
    part.begin.setFocus(Qt.FocusReason.TabFocusReason)
    for before, after in ((part.begin, part.send), (part.send, part.leave), (part.leave, part.begin)):
        assert page.window.focusWidget() is before and ring_of(part).around is before
        QTest.keyClick(before, Qt.Key.Key_Tab if after is part.leave else Qt.Key.Key_Space)
        assert page.window.focusWidget() is after and ring_of(part).around is after
    part.begin.click()
    ring_of(part).leave()
    part.leave.click()
    assert page.window.focusWidget() is part.begin and ring_of(part).around is None, "not for a hand"


def test_the_form_has_a_place_for_it_and_names_the_button_as_it_is() -> None:
    form = Path(__file__).parents[4] / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml"
    assert parse_qs(urlsplit(FORM).query)["template"] == [form.name]
    fields = {field["id"] for field in yaml.safe_load(form.read_text(encoding="utf-8"))["body"]}
    assert "report" in fields
    assert f"Settings, Diagnostics, *{Page().page.report.copy.words}*" in form.read_text(encoding="utf-8")


def test_a_report_can_be_left_alone() -> None:
    page = Page()
    QGuiApplication.clipboard().setText("what was there")
    page.page.report.begin.click()
    page.page.report.leave.click()
    assert not page.pages and not page.page.report.facts.isVisible()
    assert QGuiApplication.clipboard().text() == "what was there" and not page.page.report.sent.isVisible()


def test_a_report_can_be_taken_elsewhere() -> None:
    page = Page()
    page.hear()
    page.look(READ)
    part = page.page.report
    beside = place(part.log, page.window)
    part.copy.click()
    pump()
    copied = QGuiApplication.clipboard().text()
    assert copied.startswith("Cortex 0.7.0\nmacOS 15.6") and "connected: chrome, vscode" in copied
    assert "72" not in copied.replace("0.7.0", ""), "what the camera has read is nobody's business"
    assert part.copy.words == "Copied" and place(part.log, page.window) == beside, "nothing beside it moves"


def test_a_report_knows_this_cortex_and_this_mac() -> None:
    page = DiagnosticsPage(Store(), calendar=calendar)
    page.report.copy.click()
    assert re.match(r"Cortex \d+\.\d+\S*\nmacOS \d+\S*, \w[\w ]+\n", QGuiApplication.clipboard().text())


def test_at_most_one_button_is_filled() -> None:
    page = Page()
    page.store.lose(STOPPED)
    page.page.report.open(True)
    pump()
    assert [one.words for one in main_buttons(page.window)] == ["Open the form"]


def test_the_log_and_the_licences_are_one_press_away() -> None:
    page = Page()
    wanted: list[str] = []
    page.page.log_wanted.connect(lambda: wanted.append("the log"))
    page.page.licences_wanted.connect(lambda: wanted.append("the licences"))
    for words in ("Show the log", "Licences"):
        button(page.page, words).click()
    assert wanted == ["the log", "the licences"]


def test_the_licences_are_those_of_the_app_and_in_a_checkout_the_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())))
    monkeypatch.setattr(other_programs, "show_in_the_finder", opened.append)
    other_programs.show_licences()
    [notice] = opened
    assert "NOTICES.txt" in notice.read_text(encoding="utf-8"), "it says where every word is"

    (tmp_path / "NOTICES.txt").touch()
    monkeypatch.setattr(other_programs, "_ROOT", tmp_path)
    other_programs.show_licences()
    assert opened == [notice, tmp_path / "NOTICES.txt"]


def test_more_goes_into_the_log_only_on_request() -> None:
    page = Page()
    switch = control_of(page.page, "Write more into the log")
    assert switch.isVisible() and not switch.isChecked()
    switch.click()
    assert page.store.value("verbose") is True
    switch.click()
    assert page.store.value("verbose") is False


def test_it_fits_a_small_window() -> None:
    store = Store()
    page = DiagnosticsPage(store, calendar=calendar, system=SYSTEM)
    window = framed("diagnostics", page, store, (640, 480))
    window.show()
    pump()
    page.look.button.click()
    page.apply_look(READ)
    page.apply_state(told("chrome", happened=HAPPENED))
    pump()
    assert window.size() == QSize(640, 480) and page.content.width() <= page.viewport().width()
    assert all(one.width() <= page.content.width() for one in page.findChildren(Button) if one.isVisible())
