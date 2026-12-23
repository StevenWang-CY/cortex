"""A window without a mouse: where Tab goes, and what the other keys do."""

from __future__ import annotations

import gc
from collections.abc import Callable

import pytest
import shiboken6
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QGroupBox,
    QListWidget,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Entries, Item, Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.window import AppWindow, FloatingSheet
from cortex.tests.support.desktop import (
    assert_order_follows_the_page,
    chain,
    pump,
    shown,
    spoken,
    until,
)


def bar(*parts: QWidget) -> Bar:
    line = Bar()
    for part in parts:
        line.put(part)
    return line


def on_a_page(*parts: QWidget, height: int = 300) -> tuple[AppWindow, Page]:
    window, page = AppWindow("Test", (400, height)), Page(side=24, top=20, bottom=20)
    Column(window).put(page, takes_the_rest=True)
    for part in parts:
        page.column.put(part)
    window.show()
    window.activateWindow()
    pump()
    return window, page


def press(key: Qt.Key, more: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    here = QApplication.focusWidget()
    assert here is not None, "nobody would hear it"
    QTest.keyClick(here, key, more)
    pump()


# -- Tab --------------------------------------------------------------------


@pytest.mark.parametrize("above", [True, False], ids=["under a field", "at the top"])
def test_a_list_that_is_filled_later_has_its_place_in_the_order(above: bool) -> None:
    """A window is built first, and its document comes afterwards, many times."""

    entries = Entries()
    parts = [Field("Goal", "write")] if above else []
    window = shown(*parts, entries, bar(Button("Pause", "main"), Button("End the day")), height=400)
    entries.set_items([Item("a", "First"), Item("b", "Second")])
    pump()
    assert_order_follows_the_page(window)
    entries.set_items([Item("c", "New"), Item("b", "Second"), Item("a", "First")])
    pump()
    assert [spoken(stop) for stop in chain(window)][-5:] == [
        "New", "Second", "First", "Pause", "End the day",
    ]
    assert_order_follows_the_page(window)


def test_an_open_question_stands_where_its_button_stood() -> None:
    often = Ask("4 an hour", "How many in an hour", [("2", 2), ("4", 4)], "Keep it")
    window = shown(
        Row("Suggestions", "", Switch(True)), Row("At most", "", often),
        Row("Quiet hours", "", Switch(False)), Row("Sounds", "", Switch(False)), height=400,
    )
    often.open()
    pump()
    assert [spoken(stop) for stop in chain(window)] == [
        "Suggestions", "2", "4", "Keep it", "Quiet hours", "Sounds",
    ]
    assert_order_follows_the_page(window)
    often.close_question()
    assert_order_follows_the_page(window)


def test_in_two_columns_the_left_one_comes_first() -> None:
    window, sides = AppWindow("Settings", (700, 300)), QWidget()
    places, page = Places(["General", "Your Macs", "Privacy"], "Settings"), Page(side=24, top=20)
    page.column.put(Row("Sounds", "", Switch(True)))
    page.column.put(Row("Goals", "", Switch(True)))
    whole = Column(window)
    whole.put(sides, takes_the_rest=True)
    Column(sides).put(bar(places, page), takes_the_rest=True)
    window.show()
    window.activateWindow()
    places.go(2)
    pump()
    assert [spoken(stop) for stop in chain(window)] == ["Privacy", "Sounds", "Goals"]
    assert_order_follows_the_page(window)


@pytest.mark.parametrize("kind", ["one of several", "side by side", "with a frame", "by hand"])
def test_tab_finds_its_way_in_what_qt_has_to_hold_things(kind: str) -> None:
    """A view may use these too. Nothing in them may be lost, neither for Tab nor for Python."""

    names = ["First", "Second", "Third"]
    buttons, pages = [Button(name) for name in names], [QWidget() for _ in names]
    for button, page in zip(buttons, pages, strict=True):
        Column(page).put(bar(button))
    held: QWidget
    if kind == "one of several":
        held = several = QStackedWidget()
        for page in pages:
            several.addWidget(page)
        several.setCurrentIndex(1)
        names = ["Second"]
    elif kind == "side by side":
        held = sides = QSplitter()
        for page in pages:
            sides.addWidget(page)
    elif kind == "with a frame":
        held = QGroupBox("A frame")
        inside = QVBoxLayout(held)
        inside.addStretch()
        for page in pages:
            inside.addWidget(page)
    else:
        held = QWidget()
        held.setFixedHeight(200)
        for at in (2, 0, 1):
            pages[at].setParent(held)
            pages[at].setGeometry(0, 60 * at, 200, 40)
    window = shown(held, bar(Button("After")), height=300)
    for _ in range(2):
        assert [spoken(stop) for stop in chain(window)] == [*names, "After"]
        gc.collect()
    assert_order_follows_the_page(window)
    assert all(shiboken6.isValid(part) for part in (held, *pages, *buttons))


def test_tab_goes_from_the_tabs_to_the_page_that_is_open() -> None:
    held, pages = QTabWidget(), [QWidget() for _ in range(2)]
    for number, page in enumerate(pages):
        Column(page).put(bar(Button(f"Button {number}")))
        held.addTab(page, f"Tab {number}")
    window = shown(held, bar(Button("After")), height=300)
    held.setCurrentIndex(1)
    assert [spoken(stop) for stop in chain(window)[1:]] == ["Button 1", "After"]
    assert chain(window)[0] is held.tabBar() and all(shiboken6.isValid(page) for page in pages)


@pytest.mark.parametrize("make", [QListWidget, QPlainTextEdit, Page])
def test_whoever_holds_a_scroll_bar_still_holds_it_after_tab(make: Callable[[], QAbstractScrollArea]) -> None:
    """Python loses it to whoever looks into the container that Qt puts it in."""

    area = make()
    held = area.verticalScrollBar(), area.horizontalScrollBar(), area.viewport()
    window = shown(bar(Button("One")), area, height=300)
    chain(window)
    gc.collect()
    assert all(shiboken6.isValid(part) for part in held)


def test_an_empty_page_is_passed() -> None:
    empty = QScrollArea()
    empty.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    window = shown(bar(Button("One")), empty, bar(Button("Two")), height=300)
    assert [spoken(stop) for stop in chain(window)] == ["One", "Two"]


def test_tab_brings_into_view_what_it_reaches() -> None:
    first, buttons = Button("Above the page"), [Button(f"Button {number}") for number in range(20)]
    page = Page(side=24, top=20, bottom=20)
    for button in buttons:
        page.column.put(bar(button))
    window = AppWindow("Test", (400, 300))
    whole = Column(window, side=24)
    whole.put(first)
    whole.put(page, takes_the_rest=True, side=0)
    window.show()
    window.activateWindow()
    pump()

    def seen(part: QWidget) -> bool:
        box = QRect(part.mapTo(page.viewport(), QPoint(0, 0)), part.size())
        return page.viewport().rect().contains(box.adjusted(-5, -5, 5, 5))

    first.setFocus(Qt.FocusReason.TabFocusReason)
    for button in buttons:
        press(Qt.Key.Key_Tab)
        assert button.hasFocus() and seen(button), button.words
    first.setFocus(Qt.FocusReason.TabFocusReason)
    page.verticalScrollBar().setValue(0)
    press(Qt.Key.Key_Backtab)
    assert buttons[-1].hasFocus() and seen(buttons[-1]), "also from outside the page"


@pytest.mark.parametrize("by_key", [True, False], ids=["Tab", "mouse"])
def test_when_a_control_goes_away_the_next_one_has_the_keyboard(by_key: bool) -> None:
    """Whoever uses the mouse sees no ring then either."""

    go, after = Button("Try again"), Button("After")
    shown(bar(go), bar(after))
    if by_key:
        go.setFocus(Qt.FocusReason.TabFocusReason)
    else:
        QTest.mouseClick(go, Qt.MouseButton.LeftButton)
    assert go.hasFocus()
    go.hide()
    assert after.hasFocus() and ring_of(after).isVisible() is by_key


def test_asking_for_the_keyboard_twice_does_not_move_on() -> None:
    sheet = FloatingSheet("Suggestion")
    sheet.column.put(bar(Button("Do both", "main"), Button("Not now")))
    sheet.appear()
    for _ in range(2):
        sheet.take_keyboard()
        until(sheet.isActiveWindow)
        pump()
        assert spoken(QApplication.focusWidget()) == "Do both"


# -- the other keys ---------------------------------------------------------


def lines(count: int = 40) -> list[QWidget]:
    return [Text(f"Day {number}, 5 h 38", "row") for number in range(count)]


def test_a_page_of_words_moves_with_the_keys() -> None:
    window, page = on_a_page(*lines())
    at = page.verticalScrollBar().value
    most = page.verticalScrollBar().maximum()
    assert not chain(window) and most > 300
    press(Qt.Key.Key_Down)
    line = at()
    assert 0 < line < 60
    press(Qt.Key.Key_Up)
    assert at() == 0
    press(Qt.Key.Key_PageDown)
    turned = at()
    assert 300 - 60 <= turned < 300, "a little of what was read stays in view"
    press(Qt.Key.Key_PageUp)
    assert at() == 0
    press(Qt.Key.Key_Space)
    assert at() == turned
    press(Qt.Key.Key_Space, Qt.KeyboardModifier.ShiftModifier)
    assert at() == 0
    press(Qt.Key.Key_End)
    assert at() == most
    press(Qt.Key.Key_Home)
    assert at() == 0


def test_the_keys_that_a_control_wants_are_its_own() -> None:
    switch = Switch(False)
    switch.setAccessibleName("Sounds")
    window, page = on_a_page(switch, *lines())
    switch.setFocus(Qt.FocusReason.TabFocusReason)
    press(Qt.Key.Key_Space)
    assert switch.isChecked() and page.verticalScrollBar().value() == 0
    press(Qt.Key.Key_PageDown)
    assert page.verticalScrollBar().value() > 0, "what the control does not want is for the page"
    assert window.isVisible()


def test_beside_a_list_of_places_the_keys_move_the_page() -> None:
    window, page = AppWindow("Days", (400, 300)), Page()
    places = Places(["Today", "Days"], "Places", across=True)
    whole = Column(window, side=24, top=20)
    whole.put(bar(places))
    whole.put(page, takes_the_rest=True)
    for line in lines():
        page.column.put(line)
    window.show()
    window.activateWindow()
    pump()
    places.places[0].setFocus(Qt.FocusReason.TabFocusReason)
    press(Qt.Key.Key_PageDown)
    assert page.verticalScrollBar().value() > 0


def test_a_sheet_that_is_too_high_moves_too() -> None:
    sheet = FloatingSheet("Suggestion")
    for line in lines(80):
        sheet.column.put(line)
    sheet.appear()
    sheet.activateWindow()
    until(sheet.isActiveWindow)
    QTest.keyClick(sheet, Qt.Key.Key_End)
    assert sheet.page.verticalScrollBar().value() == sheet.page.verticalScrollBar().maximum() > 0


def test_a_question_at_the_foot_of_the_page_is_brought_into_view() -> None:
    """Its answers stand under the row, where the page may have ended."""

    answers = [("1 an hour", 1), ("2 an hour", 2), ("4 an hour", 4), ("As many as it takes", 0)]
    often = Ask("4 an hour", "How many in an hour", answers, "Keep it")
    window, page = on_a_page(*lines(20), Row("At most", "Suggestions in one hour.", often))
    page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
    QTest.mouseClick(often.button, Qt.MouseButton.LeftButton)
    pump()
    last = often.choices[-1]
    until(lambda: last.mapTo(window, last.rect().bottomLeft()).y() < window.height())
