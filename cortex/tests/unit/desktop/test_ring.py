"""The ring around what the keyboard is on."""

from __future__ import annotations

import subprocess
import sys

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from cortex.apps.desktop_shell.theme.focus import Ring, ring_of
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.tests.support.desktop import picture, pump, shown, until


def bar(*parts: QWidget) -> Bar:
    line = Bar()
    for part in parts:
        line.put(part)
    return line


def test_nobody_has_the_keyboard_until_somebody_presses_tab() -> None:
    one, two = Button("One"), Button("Two")
    window = shown(bar(one, two))
    assert not one.hasFocus() and not ring_of(one).isVisible()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert one.hasFocus() and ring_of(one).isVisible(), "the first Tab goes to the first"
    assert window.isVisible()


def test_only_the_keyboard_shows_the_ring() -> None:
    one, two = Button("One"), Button("Two")
    window = shown(bar(one, two))
    QTest.mouseClick(two, Qt.MouseButton.LeftButton)
    assert two.hasFocus() and not ring_of(two).isVisible()
    QTest.keyClick(two, Qt.Key.Key_Tab)
    assert one.hasFocus() and ring_of(one).isVisible() and ring_of(one).around is one
    QTest.mouseClick(one, Qt.MouseButton.LeftButton)
    assert not ring_of(one).isVisible(), "whoever takes the mouse does not need it"
    assert window.isVisible()


def test_the_ring_goes_when_the_keyboard_goes_on_to_words() -> None:
    """A text field shows by itself that it has the keyboard, and tells the ring nothing."""

    one, goal = Button("One"), Field("Goal")
    shown(bar(one), goal)
    one.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(one, Qt.Key.Key_Tab)
    assert goal.line.hasFocus() and not ring_of(one).isVisible()


def test_a_question_that_is_open_from_the_beginning_has_no_ring() -> None:
    question = Ask("Pause", "Pause for how long", [("15 min", 15)], "Keep going", kind="main")
    question.open()
    window = shown(bar(question))
    assert not [ring for ring in window.findChildren(Ring) if ring.isVisible()]


def test_a_click_goes_through_the_ring() -> None:
    one = Button("One", "main")
    window = shown(bar(one))
    heard: list[bool] = []
    one.clicked.connect(lambda on: heard.append(on))
    one.setFocus(Qt.FocusReason.TabFocusReason)
    middle = one.mapTo(window, one.rect().center())
    assert ring_of(one).isVisible() and ring_of(one).geometry().contains(middle)
    # Sent to the window of the system, which looks for what is under the pointer.
    QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, pos=middle)
    assert heard == [False]


def test_the_ring_lies_above_what_came_after_it() -> None:
    window = shown(bar(Button("One")))
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    page, late = QWidget(window), Button("Two", "main")
    page.setAutoFillBackground(True)
    page.setGeometry(0, 0, 200, 80)
    late.setParent(page)
    late.setGeometry(20, 20, 80, 30)
    page.show()
    late.setFocus(Qt.FocusReason.TabFocusReason)
    assert picture(window).pixelColor(16, 35) == palette_of(late).ink
    corner = picture(window).copy(15, 15, 6, 6)
    assert len({corner.pixelColor(x, y).rgb() for x in range(6) for y in range(6)}) > 3, "a round one, and smooth"


def test_a_window_that_belongs_to_another_has_a_ring_of_its_own() -> None:
    window = shown(bar(Button("One")))
    child, inside = QDialog(window), Button("Inside")
    Column(child).put(inside)
    child.show()
    assert ring_of(inside).parentWidget() is child


def test_the_ring_lies_around_the_button_and_goes_where_it_goes() -> None:
    one, above = Button("One", "main"), Text("above")
    window = shown(above, bar(one))
    one.setFocus(Qt.FocusReason.TabFocusReason)
    ring = ring_of(one)
    at = one.mapTo(window, QPoint(0, 0))
    assert ring.geometry().contains(one.rect().translated(at)) and ring.width() == one.width() + 10
    assert picture(window).pixelColor(at.x() - 4, at.y() + 15) == palette_of(one).ink
    above.setText("above, and now a text that needs more than a single line in this window")
    window.resize(window.width(), 200)
    pump()
    moved = one.mapTo(window, QPoint(0, 0))
    assert moved.y() > at.y() and ring.geometry().topLeft() == moved - QPoint(5, 5)
    one.hide()
    pump()
    assert not ring.isVisible()


def test_the_ring_waits_while_another_window_is_in_front() -> None:
    one, above = Button("One"), LiveText("")
    window = shown(above, bar(one), height=200)
    one.setFocus(Qt.FocusReason.TabFocusReason)
    other = shown(bar(Button("Elsewhere")))
    until(other.isActiveWindow)
    assert not ring_of(one).isVisible()
    before = one.y()
    above.tell("Something changed in the window behind")
    pump()
    assert one.y() > before and not ring_of(one).isVisible()
    window.activateWindow()
    until(window.isActiveWindow)
    assert ring_of(one).isVisible()


def test_the_ring_follows_only_what_it_is_around(monkeypatch: pytest.MonkeyPatch) -> None:
    """All others would cost something with everything that happens to them, for good."""

    window = shown(bar(Button("One")), bar(Button("Two")), height=200)
    one, two = window.findChildren(Button)
    for button in (one, two, one, two):
        button.setFocus(Qt.FocusReason.TabFocusReason)
    ring = ring_of(two)
    before = len(ring._followed)
    followed: list[QWidget | None] = []
    monkeypatch.setattr(Ring, "follow", lambda ring: followed.append(ring.around))
    one.resize(one.width() + 5, one.height())
    assert followed == [] and before == 1
    two.resize(two.width() + 5, two.height())
    assert followed == [two]


def test_after_a_click_no_ring_comes_back_when_the_page_changes() -> None:
    """The window was behind another one, and meanwhile the keyboard was sent elsewhere in it."""

    above, one, two = LiveText(""), Button("One"), Button("Two")
    window = shown(above, bar(one, two), height=200)
    one.setFocus(Qt.FocusReason.TabFocusReason)
    other = shown(bar(Button("Elsewhere")))
    until(other.isActiveWindow)
    two.setFocus()
    window.activateWindow()
    until(window.isActiveWindow)
    one.setFocus(Qt.FocusReason.MouseFocusReason)
    above.tell("One moment")
    pump()
    assert one.hasFocus() and not ring_of(one).isVisible()


def test_whoever_uses_the_mouse_sees_no_ring_after_coming_back_either() -> None:
    one = Button("One")
    window = shown(bar(one))
    QTest.mouseClick(one, Qt.MouseButton.LeftButton)
    other = shown(bar(Button("Elsewhere")))
    until(other.isActiveWindow)
    window.activateWindow()
    until(window.isActiveWindow)
    assert one.hasFocus() and not ring_of(one).isVisible()


def test_the_ring_scrolls_with_the_page() -> None:
    page = Page(side=24, top=20, bottom=20)
    buttons = [Button(f"Button {number}") for number in range(30)]
    for button in buttons:
        page.column.put(bar(button))
    window = shown()
    page.setParent(window)
    page.resize(300, 200)
    page.show()
    pump()
    buttons[0].setFocus(Qt.FocusReason.TabFocusReason)
    ring = ring_of(buttons[0])
    assert ring.parentWidget() is page.widget()
    before = ring.mapTo(window, QPoint(0, 0)).y()
    page.verticalScrollBar().setValue(50)
    pump()
    assert ring.mapTo(window, QPoint(0, 0)).y() == before - 50


# -- when things are deleted ------------------------------------------------


@pytest.mark.parametrize("gone", ["the control", "the row it is in"])
def test_what_is_deleted_takes_its_ring_along(gone: str) -> None:
    unlink, end = Button("Unlink", "stop"), Button("End the day")
    question = Ask("Pause", "Pause for how long", [("15 min", 15)], "Keep going", kind="main")
    row = Row("Mac Studio", "Away, last here at 14:02", unlink, role="head")
    heard: list[bool] = []
    end.clicked.connect(lambda on: heard.append(on))
    shown(row, bar(question, end))
    unlink.setFocus(Qt.FocusReason.TabFocusReason)
    ring = ring_of(unlink)
    assert ring.isVisible()
    (unlink if gone == "the control" else row).deleteLater()
    pump()
    assert not ring.isVisible() and ring.around is None
    QTest.mouseClick(end, Qt.MouseButton.LeftButton)
    assert heard == [False], "the next click is heard"
    question.button.setFocus(Qt.FocusReason.TabFocusReason)
    assert ring.isVisible() and ring.around is question.button
    QTest.keyClick(question.button, Qt.Key.Key_Space)
    assert question.is_open and ring.around is question.choices[0]


def test_when_a_former_place_is_deleted_the_ring_stays_where_it_is() -> None:
    one, two = Button("One"), Button("Two")
    shown(bar(one), bar(two))
    one.setFocus(Qt.FocusReason.TabFocusReason)
    two.setFocus(Qt.FocusReason.TabFocusReason)
    one.deleteLater()
    pump()
    assert ring_of(two).isVisible() and ring_of(two).around is two


def test_a_place_that_was_left_behind_another_window_is_left_for_good() -> None:
    """The keyboard was sent elsewhere meanwhile, and Qt tells only the place where it is now."""

    one, two, three = Button("One"), Button("Two"), Button("Three")
    window = shown(bar(one), bar(two), bar(three), height=200)
    one.setFocus(Qt.FocusReason.TabFocusReason)
    other = shown(bar(Button("Elsewhere")))
    until(other.isActiveWindow)
    two.setFocus()
    window.activateWindow()
    until(window.isActiveWindow)
    assert ring_of(two).around is None
    three.setFocus(Qt.FocusReason.TabFocusReason)
    one.deleteLater()
    pump()
    assert ring_of(three).isVisible() and ring_of(three).around is three


def test_the_program_may_end_with_the_ring_on_the_screen() -> None:
    """Qt takes the windows apart then, and still tells the ring about every step."""

    script = """
from PySide6.QtCore import Qt
from cortex.apps.desktop_shell.ui.button import Button
from cortex.tests.support.desktop import application, shown
running = application()
button = Button("Pause")
shown(button)
button.setFocus(Qt.FocusReason.TabFocusReason)
"""
    ended = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert (ended.returncode, ended.stderr) == (0, "")
