"""The window of the app: three places, and what leads to them."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.palette import theme
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views import stack
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.now import STARTING, STOPPING
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.schemas.views import PauseAct
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.today import ZONE, Elsewhere, page
from cortex.services.presentation.words import Calendar
from cortex.tests.support.desktop import (
    assert_all_named,
    assert_at_rest,
    assert_in_the_colours_of_the_design,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    assert_quiet,
    assert_readable,
    chain,
    place,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.support.settings import button
from cortex.tests.support.today import day, go, main_window

# -- places -----------------------------------------------------------------


def test_it_opens_at_today_and_each_place_is_one_press_away() -> None:
    made = main_window()
    assert made.place == "today" and made.today.isVisible()
    for where in ("days", "settings", "today"):
        go(made, where)
        there = {name: getattr(made, name).isVisible() for name in ("today", "days", "settings")}
        assert made.place == where and there == {name: name == where for name in there}


def test_whoever_asks_for_a_place_gets_it_in_front_of_everything() -> None:
    made = main_window()
    raised: list[bool] = []
    made.raise_ = lambda: raised.append(True)
    until(shown(Text("the editor")).isActiveWindow)
    made.show_place("settings", "macs")
    until(made.isActiveWindow)
    assert made.place == "settings" and made.settings.opened == "macs" and raised
    assert made.head.places.here == 2, "the places say so too"
    for goes_away in (made.close, lambda: made.setWindowState(Qt.WindowState.WindowMinimized)):
        goes_away()
        made.show_place("today")
        until(made.isActiveWindow)
        assert made.isVisible() and not made.isMinimized() and made.place == "today"
    assert made.head.places.here == 0


def test_the_name_of_the_place_one_is_at_leads_back_to_its_first_page() -> None:
    made = main_window()
    went: list[str] = []
    made.days.close_day = lambda: went.append("the list")
    made.settings.open = went.append
    for where in ("today", "days", "settings"):
        go(made, where)
        assert went == [], "whoever comes back finds it as they left it"
        go(made, where)
        assert went == {"today": [], "days": ["the list"], "settings": ["general"]}[where] and made.place == where
        went.clear()


def test_a_page_belongs_to_the_settings_and_may_be_left_open() -> None:
    made = main_window()
    made.show_place("days", "macs")
    made.show_place("settings")
    assert not hasattr(made.settings, "opened")


def test_command_comma_goes_to_the_settings() -> None:
    made = main_window()
    QTest.keySequence(made, QKeySequence("Ctrl+,"))
    assert made.place == "settings"


def test_one_key_pauses_and_resumes_from_every_place() -> None:
    """And shows where it is said that it is paused, or that nobody has answered."""

    made, said = main_window(), []
    made.today.paused.connect(said.append)
    go(made, "days")
    QTest.keySequence(made, QKeySequence("Ctrl+Shift+P"))
    assert said == [PauseAct(kind="pause")] and made.place == "today"
    made.today.apply_day(day("paused", rev=2))
    QTest.keySequence(made, QKeySequence("Ctrl+Shift+P"))
    assert said[1:] == [PauseAct(kind="resume")]


def test_a_key_that_is_held_down_pauses_once() -> None:
    made, said = main_window(), []
    made.today.paused.connect(lambda act: (said.append(act), made.today.apply_day(day("paused", rev=2))))
    keys, held = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier, made.windowHandle()
    for again in (False, True, True):
        event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_P, keys, "", again)
        QApplication.sendEvent(held, event)
        pump()
    assert said == [PauseAct(kind="pause")]


def test_arrows_go_from_place_to_place_and_tab_on_to_the_page() -> None:
    made = main_window()
    assert spoken(chain(made)[0]) == "Today"
    assert_order_follows_the_page(made)
    made.head.places.places[0].setFocus(Qt.FocusReason.TabFocusReason)
    for name, where in (("Days", "days"), ("Settings", "settings")):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        pump()
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
        assert spoken(QApplication.focusWidget()) == name and made.place == where


def test_after_going_somewhere_from_the_menu_bar_a_space_presses_nothing() -> None:
    """Coming back, Qt would give the keyboard to what had it here last, without a ring. After
    writing that is a button which is not even there."""

    made = main_window()
    pressed: list[object] = []
    made.today.paused.connect(pressed.append)
    made.today.foot.end.setFocus()
    made.show_place("settings")
    made.show_place("today")
    assert made.focusWidget() is made
    made.today.goal.begin()
    pump()
    for _ in range(3):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert spoken(QApplication.focusWidget()) == "Set the goal"
    made.show_place("days")
    made.show_place("today")
    assert made.focusWidget() is made
    QTest.keyClick(made, Qt.Key.Key_Space)
    assert pressed == [] and made.today.goal.field is None


def on_a_low_screen(made: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    """So low that not all of Today finds room."""

    monkeypatch.setattr(made, "_room", lambda: QRect(0, 0, 1280, 480))
    made.today.settled.emit()
    pump()
    assert made.size() == QSize(400, 480)


def test_tab_comes_from_the_places_to_the_beginning_of_a_page_that_was_scrolled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = main_window()
    on_a_low_screen(made, monkeypatch)
    page = made.today.page
    stops = chain(made)
    assert page.verticalScrollBar().value() > 0, "it has followed Tab down the page"
    made.head.places.places[0].setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    pump()
    assert QApplication.focusWidget() is made.today.goal.headline is stops[1]
    seen = page.viewport().rect().translated(page.viewport().mapTo(made, QPoint(0, 0)))
    assert seen.contains(place(made.today.goal.headline, made))
    assert [spoken(stop) for stop in stops[-2:]] == ["Pause", "End the day"]


@pytest.mark.parametrize("kind", ["day", "night"])
def test_on_a_low_screen_everything_can_still_be_read_and_reached(
    kind: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    theme().show(kind)
    made = main_window()
    on_a_low_screen(made, monkeypatch)
    assert made.today.page.verticalScrollBar().maximum() > 0
    for question in (
        assert_nothing_clipped, assert_readable, assert_all_named, assert_quiet, assert_in_the_colours_of_the_design,
    ):
        question(made)
    assert [spoken(stop) for stop in chain(made)][-3:] == [
        "A practical guide to distributed tracing, 29 min left", "Pause", "End the day",
    ]


def test_the_head_stands_between_the_two_edges_of_the_page_below() -> None:
    made = main_window()
    brand, places, first = (place(part, made) for part in (made.head.brand, made.head.places, made.today.goal.headline))
    assert (brand.left(), places.right()) == (first.left(), first.right()) == (24, 375)
    assert brand.right() < places.left() and brand.center().y() == pytest.approx(places.center().y(), abs=1)
    assert [seen.words for seen in read(made)][:4] == ["Cortex", "Today", "Days", "Settings"]


def test_the_mark_parts_into_two_bars_whenever_nothing_is_measured() -> None:
    """Paused, ended, or not there at all."""

    made = main_window()
    assert not made.head.brand.held
    for rev, state in ((2, "paused"), (4, "day ended")):
        made.today.apply_day(day(state, rev=rev))
        assert made.head.brand.held
        made.today.apply_day(day(rev=rev + 1))
        assert not made.head.brand.held
    for away in (STOPPING, STOPPED, STARTING):
        made.today.apply_away(away)
        assert made.head.brand.held
    made.today.apply_away(None)
    made.today.apply_day(day(rev=1))
    assert not made.head.brand.held


@pytest.mark.parametrize(("state", "held"), [("paused", True), ("two Macs", False)])
def test_a_window_that_opens_during_a_pause_has_the_mark_of_one(state: str, held: bool) -> None:
    made = MainWindow(page(day(state)), Elsewhere, Elsewhere, {})  # type: ignore[arg-type]
    assert made.head.brand.held is held


def test_closing_it_ends_nothing() -> None:
    made = main_window()
    heard: list[object] = []
    for signal in (made.today.paused, made.today.remedy_wanted, made.today.goal_set):
        signal.connect(lambda *what: heard.append(what))
    QTest.keySequence(made, QKeySequence(QKeySequence.StandardKey.Close))
    assert not made.isVisible() and heard == []


def test_what_the_other_places_need_does_not_push_the_buttons_out_of_this_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = main_window()
    for other in (made.days, made.settings):
        other.setMinimumSize(700, 600)
    on_a_low_screen(made, monkeypatch)
    assert made.today.size() == QSize(400, 480 - made.head.height())


def test_a_place_is_built_when_somebody_goes_there_and_once() -> None:
    built: list[str] = []

    def places(name: str) -> Any:
        return lambda: (built.append(name), Elsewhere())[1]

    made = MainWindow(page(day()), places("days"), places("settings"), {})
    made.show_place("today")
    assert built == [], "nobody waits for what they have not asked for"
    for where in ("days", "today", "days", "settings", "days"):
        go(made, where)
        assert made.place == where
    assert built == ["days", "settings"]


class NotToday:
    """What builds a place, and cannot."""

    def __init__(self) -> None:
        self.fails = True

    def __call__(self) -> Any:
        if self.fails:
            raise RuntimeError("planted")
        return Elsewhere()


@pytest.mark.usefixtures("meant")
@pytest.mark.parametrize("log", [True, False])
def test_a_place_that_cannot_be_built_says_so_and_takes_nothing_along(
    monkeypatch: pytest.MonkeyPatch, log: bool
) -> None:
    monkeypatch.setattr(stack, "has_log", lambda: log)
    days, wanted = NotToday(), []
    made = MainWindow(page(day()), days, Elsewhere, {})
    made.remedy_wanted.connect(wanted.append)
    made.show_place("days")
    until(made.isActiveWindow)
    said = [seen.words for seen in read(made)][4:]
    assert said == ["This page can’t be shown.", *["Show the log"] * log] and made.place == "days"
    assert_nothing_clipped(made)
    assert_order_follows_the_page(made)
    if log:
        button(made, "Show the log").click()
    assert wanted == ["log"] * log
    go(made, "settings")
    assert made.settings.isVisible() and "This page can’t be shown." not in str(read(made))
    go(made, "days")
    days.fails = False
    go(made, "days")
    assert made.days.isVisible(), "whoever goes there again has it tried once more"


def test_the_real_pages_have_a_place_in_it() -> None:
    made = MainWindow(
        page(day()), lambda: DaysPage(calendar=lambda: Calendar(ZONE)),
        lambda: SettingsPage({"general": QWidget}, Store()), {},
    )
    made.show_place("today")
    for where in ("days", "settings", "today"):
        for _ in range(2):
            go(made, where)
            assert made.place == where and getattr(made, where).isVisible()
        if where != "today":
            least = getattr(made, where).LEAST
            assert made.minimumSize() == QSize(*least), "each says what it can live with"


def test_at_rest_nothing_runs_in_it() -> None:
    made = main_window()
    for where in ("today", "days", "settings"):
        made.show_place(where)
        assert_at_rest(made)
