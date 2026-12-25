"""The first day at the keyboard alone, and by ear."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.scripts.desktop_scenes.programs import talking
from cortex.tests.support.desktop import pump
from cortex.tests.unit.desktop.drawer import FROM_ANTHROPIC
from cortex.tests.unit.desktop.first_day import NAMES, Day
from cortex.tests.unit.desktop.listening import everything_read_out

# -- the keyboard -----------------------------------------------------------


def test_it_can_be_gone_through_with_the_keyboard_alone(tmp_path: Path) -> None:
    day = Day(tmp_path)
    at = day.tab(2)
    assert at is day.window.main and ring_of(at).around is at, "the line is one place to stop at"
    QTest.keyClick(at, Qt.Key.Key_Return)
    pump()
    assert day.here == "Focus and strain" and day.window.focusWidget() is day.window.main
    QTest.keyClick(day.window.main, Qt.Key.Key_Return)
    pump()
    assert day.here == "Browser and editor" and day.window.focusWidget() is day.window.aside
    QTest.keyClick(day.window.aside, Qt.Key.Key_Return)
    pump()
    at = day.window.focusWidget()
    assert day.here == "Claude" and at is day.window.aside, "the main button has nothing to do yet"
    assert ring_of(day.window.aside).around is at
    line = day.key_line
    line.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClicks(line, FROM_ANTHROPIC)
    QTest.keyClick(line, Qt.Key.Key_Return)
    pump()
    assert day.here == "Another Mac" and day.window.focusWidget() is day.window.main, "and not at a longer way"
    QTest.keyClick(day.window.main, Qt.Key.Key_Return)
    pump()
    assert day.ended == [""]


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Space])
@pytest.mark.parametrize(("begins", "after", "then"), [
    ("What it does", "Focus and strain", "Browser and editor"), ("Browser and editor", "Claude", "Another Mac"),
])
def test_a_key_pressed_several_times_goes_on_by_one_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: Qt.Key, begins: str, after: str, then: str
) -> None:
    """The button is in the same place at every stop, and means something else at each, also
    where it has the same words."""

    day = Day(tmp_path)
    day.go_to(begins)
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    (day.window.main if begins == "What it does" else day.window.aside).setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(6):
        QTest.keyClick(day.window.focusWidget(), key)
        pump()
    assert day.here == after and day.progress.done == (NAMES.index(begins),) and day.ended == []
    QTest.qWait(450)
    QTest.keyClick(day.window.focusWidget(), key)
    pump()
    assert day.here == then, "whoever has seen it goes on"


@pytest.mark.parametrize("clicks", [
    [QTest.mouseDClick], [QTest.mouseDClick, QTest.mouseClick], [QTest.mouseDClick, QTest.mouseDClick],
], ids=["two", "three", "four"])
@pytest.mark.parametrize(("begins", "after"), [
    ("What it does", "Focus and strain"), ("Focus and strain", "Browser and editor"),
    ("Browser and editor", "Claude"), ("Claude", "Another Mac"),
])
def test_quick_clicks_go_on_by_one_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clicks: list[Callable[..., None]], begins: str,
    after: str,
) -> None:
    """The kit takes no notice of the second half of a double click. The third click is a press
    like any other, and nobody has read yet what stands there by then. That may be the same words
    once more: with Claude switched on, two stops in a row say "Go on"."""

    day = Day(tmp_path, claude=begins == "Focus and strain")
    day.go_to(begins)
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    button = day.window.main if day.window.main.isVisible() and day.window.main.isEnabled() else day.window.aside
    at, below = button.mapTo(day.window, QPoint(12, 12)), day.window.windowHandle()
    press = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at
    for click in clicks:
        click(below, *press)
        pump()
    assert day.here == after and day.ended == []
    assert day.progress.done == (NAMES.index(begins),)
    if after == NAMES[-1]:
        return
    QTest.qWait(450)
    day.press(day.buttons()[0])
    assert day.here == NAMES[NAMES.index(after) + 1], "whoever has seen it goes on"


def test_connect_pressed_twice_does_not_pass_the_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    day = Day(tmp_path)
    day.go_to("Browser and editor")
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    day.window.findChildren(ProgramRows)[0].rows["chrome"].act.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(3):
        QTest.keyClick(day.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    assert day.here == "Browser and editor" and day.buttons() == ["Go on"]


def test_arrows_go_along_the_line(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.tab()
    stops = day.window.route.stops
    for before, at, name in zip(stops, stops[1:], NAMES[1:], strict=False):
        QTest.keyClick(before, Qt.Key.Key_Down)
        pump()
        assert day.here == name and day.window.focusWidget() is at and ring_of(at).around is at


def test_whoever_types_is_not_taken_away_from_the_line(tmp_path: Path) -> None:
    """With the last letter gone there is nothing to keep, and the main button waits."""

    day = Day(tmp_path)
    day.go_to("Claude")
    line = day.key_line
    line.setFocus()
    QTest.keyClicks(line, "A")
    QTest.keyClick(line, Qt.Key.Key_Backspace)
    pump()
    assert day.buttons() == ["Go on without it"] and day.window.focusWidget() is line


def test_the_keyboard_stays_at_the_two_buttons_while_a_key_is_kept(tmp_path: Path) -> None:
    """For a moment there is neither a key to keep nor Claude switched on."""

    day = Day(tmp_path)
    day.go_to("Claude")
    day.key_line.setText(FROM_ANTHROPIC)
    day.window.main.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(day.window.main, Qt.Key.Key_Return)
    pump()
    there = day.window.main
    assert day.here == "Another Mac" and day.window.focusWidget() is there and ring_of(there).around is there


def test_the_keyboard_stays_at_the_two_buttons_when_one_of_them_goes(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Browser and editor")
    day.window.aside.setFocus(Qt.FocusReason.TabFocusReason)
    day.programs.hear(talking("chrome"))
    pump()
    assert day.buttons() == ["Go on"]
    assert day.window.focusWidget() is day.window.main and ring_of(day.window.main).around is day.window.main


# -- for those who listen ---------------------------------------------------


def test_each_stop_is_read_out_and_comes_before_its_buttons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard = everything_read_out(monkeypatch)
    day = Day(tmp_path)
    assert heard == [], "whoever opens a window reads it by themselves"
    day.press("Begin")
    [said] = heard
    assert said.startswith("Cortex can tell how long you stay with one thing. The line of your day")
    assert day.words.index("Estimate focus and strain") < day.words.index("Go on")
