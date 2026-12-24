"""The app's own window, and the sheet over everybody else's."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QKeyEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, theme
from cortex.apps.desktop_shell.ui import window as ui_window
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.rule import Rule
from cortex.apps.desktop_shell.ui.stops import Stop, Stops
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.window import AppWindow, FloatingSheet
from cortex.tests.support.desktop import (
    assert_at_rest,
    assert_nothing_clipped,
    chain,
    picture,
    pixels,
    pump,
    shown,
    until,
)

LONG = "Rewrite the section on failure models so that a reader who has never seen a fencing token understands why it is needed. "


# -- the app's own window ---------------------------------------------------


def test_command_w_puts_it_away_and_escape_never() -> None:
    """Escape leaves a line or a question. Whoever presses it twice to be sure keeps the window."""

    window = shown(Text("Today"))
    for _ in range(3):
        QTest.keyClick(window, Qt.Key.Key_Escape)
    assert window.isVisible()
    QTest.keySequence(window, QKeySequence(QKeySequence.StandardKey.Close))
    pump()
    assert not window.isVisible()


def test_whoever_asks_for_it_gets_it_in_front_wherever_it_is() -> None:
    """Closed, in the Dock, or behind other windows."""

    window = shown(Text("Today"))
    raised: list[bool] = []
    window.raise_ = lambda: raised.append(True)  # type: ignore[method-assign]
    for goes in (
        window.close, lambda: window.setWindowState(Qt.WindowState.WindowMinimized),
        lambda: until(shown(Text("the editor")).isActiveWindow),
    ):
        goes()
        raised.clear()
        window.come_forward()
        until(window.isActiveWindow)
        assert window.isVisible() and not window.isMinimized() and raised


def test_it_is_never_larger_than_the_screen_it_opens_on() -> None:
    """The title bar counts too: what somebody holds the window by would be out of reach."""

    window, bar = AppWindow("Test", (700, 2000), (500, 1200)), 28
    window.frameGeometry = lambda: QRect(window.pos(), window.size() + QSize(0, bar))  # type: ignore[method-assign]
    window.show()
    room = window.screen().availableGeometry()
    assert window.height() == room.height() - bar and room.contains(window.frameGeometry())
    window.close()


def test_the_menu_of_windows_and_the_voice_have_a_name_for_each() -> None:
    assert AppWindow("Cortex", (400, 700)).windowTitle() == "Cortex"
    sheet = FloatingSheet("Suggestion")
    assert sheet.windowTitle() == sheet.accessibleName() == "Suggestion"


def test_it_opens_in_the_middle_and_stays_on_the_screen_when_it_grows() -> None:
    window = AppWindow("Cortex", (400, 700), (400, 500))
    window.show()
    room = window.screen().availableGeometry()
    assert (window.geometry().center() - room.center()).manhattanLength() <= 2
    assert (window.minimumWidth(), window.minimumHeight()) == (400, 500)
    window.move(room.right() - 420, 50)
    window.set_size((860, 640))
    assert room.contains(window.geometry()) and window.y() == 50
    window.move(20, 20)
    window.close()
    window.show()
    assert window.pos() == QPoint(20, 20), "it opens again where it was left"
    window.close()


def test_the_sheet_is_told_to_float_over_other_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    floating: list[object] = []
    monkeypatch.setattr(mac_native, "float_above", lambda widget: floating.append(widget))
    sheet, _ = card()
    assert floating == [], "there is no window of the system yet"
    sheet.appear()
    assert floating == [sheet]


def test_the_title_bar_becomes_part_of_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    dressed: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        mac_native, "dress", lambda _w, ground, *, dark: dressed.append((ground, dark))
    )
    window = AppWindow("Cortex", (400, 300))
    assert dressed == [], "there is no window of the system yet"
    window.show()
    theme().show("night")
    assert dressed == [(DAY.paper.name(), False), (NIGHT.paper.name(), True)]
    window.close()


# -- dressing, without a Mac's screen ---------------------------------------


class SystemWindow:
    """Writes down what it is told, as an ``NSWindow`` would do it."""

    def __init__(self) -> None:
        self.told: dict[str, Any] = {}

    def __getattr__(self, name: str) -> Any:
        return lambda *value: self.told.__setitem__(name, value[0] if value else True)


def test_what_the_system_window_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    class Appearance:
        appearanceNamed_ = staticmethod(lambda name: name)

    class Colour:
        colorWithSRGBRed_green_blue_alpha_ = staticmethod(lambda *parts: parts)

    class AppKit:
        NSAppearance, NSColor = Appearance, Colour

    window = SystemWindow()
    monkeypatch.setattr(mac_native, "appkit", lambda: AppKit)
    monkeypatch.setattr(mac_native, "window_of", lambda _widget: window)
    assert mac_native.dress(object(), "#FF0000", dark=True)
    assert window.told == {
        "setAppearance_": "NSAppearanceNameDarkAqua", "setBackgroundColor_": (1.0, 0.0, 0.0, 1.0),
        "setTitlebarAppearsTransparent_": True, "setTitleVisibility_": 1,
    }
    sheet = SystemWindow()
    monkeypatch.setattr(mac_native, "window_of", lambda _widget: sheet)
    assert mac_native.float_above(object())
    assert sheet.told["setCollectionBehavior_"] == 1 | 256, "on every space, beside full screens"


def test_without_the_macs_own_windows_nothing_is_dressed() -> None:
    """Offscreen, a window handle is a number. AppKit would take it for an address and crash."""

    window = shown(Text("Today"))
    assert not mac_native.dress(window, "#FFFFFF", dark=False)
    assert not mac_native.float_above(window)


# -- a sheet ----------------------------------------------------------------


def card(text: str = "Short.") -> tuple[FloatingSheet, LiveText]:
    sheet = FloatingSheet("Suggestion")
    words = LiveText(text)
    sheet.column.put(Text("The same error, nine times in ten minutes.", "title"))
    sheet.column.put(words, 7)
    bar = Bar()
    bar.put(Button("Do both", "main"))
    sheet.column.put(bar, 12)
    return sheet, words


def needed(sheet: FloatingSheet) -> int:
    return sheet.page.widget().heightForWidth(sheet.width())


def test_a_sheet_is_as_high_as_this_card_and_not_as_the_last_one() -> None:
    """Qt passes a change on one layout at a time. Asked too early, it names the old height."""

    sheet, words = card()
    sheet.appear()
    first = sheet.height()
    for text in (LONG * 3, "Short.", LONG, "", LONG * 2):
        words.tell(text)
        sheet.appear()
        at_once = sheet.height()
        pump(10)
        assert at_once == sheet.height() == needed(sheet), "it had to be corrected later"
        assert_nothing_clipped(sheet)
    words.tell("Short.")
    pump(10)
    assert sheet.height() == first, "also without being asked"


def test_a_sheet_with_other_parts_has_its_height_at_once() -> None:
    """A window that is too low for one turn and right in the next one jumps."""

    sheet, stops = FloatingSheet("Suggestion"), Stops("What it changes")
    sheet.column.put(Text("The same error for eight minutes.", "title"))
    sheet.column.put(stops, 14)
    stops.set_stops([Stop("a", "Open the docs", "docs.python.org")])
    sheet.appear()
    until(lambda: sheet.windowOpacity() == 1)
    for change in (
        lambda: stops.set_stops([Stop(str(number), "Another step", "VS Code") for number in range(5)]),
        lambda: sheet.column.put(Text("Why this")),
        lambda: stops.set_stops([]),
    ):
        change()
        sheet.fit()
        at_once = sheet.height()
        pump(10)
        assert sheet.height() == at_once
        assert_nothing_clipped(sheet)


def test_a_sheet_rests_again_after_every_change() -> None:
    sheet, words = card()
    sheet.appear()
    until(lambda: not sheet._presence.moving)
    assert_at_rest(sheet)
    for change in (
        lambda: words.tell("for three more minutes"),
        lambda: theme().show("night"),
        lambda: sheet.column.put(Text("One part more."), 4),
    ):
        change()
        assert_at_rest(sheet)
        assert sheet.height() == needed(sheet)


def test_nested_parts_count_at_once() -> None:
    """Three widgets inside one another are three rounds of events for Qt."""

    sheet = FloatingSheet("Suggestion")
    boxes = [QWidget() for _ in range(3)]
    for outer, inner in zip(boxes, boxes[1:], strict=False):
        Column(outer).put(inner)
    words = LiveText("Short.")
    Column(boxes[-1]).put(words)
    sheet.column.put(boxes[0])
    sheet.appear()
    pump(20)
    heights = []
    for text in (LONG * 4, "Short.", LONG * 2):
        words.tell(text)
        sheet.appear()
        at_once = sheet.height()
        pump(20)
        assert at_once == sheet.height(), "it had to be corrected later"
        heights.append(at_once)
    assert heights[1] < heights[2] < heights[0]


def test_what_is_higher_than_the_screen_scrolls() -> None:
    sheet, words = card(LONG * 60)
    sheet.appear()
    room = sheet.screen().availableGeometry()
    pump()
    assert sheet.height() == room.height() - 2 * sheet.MARGIN < needed(sheet)
    bar = sheet.page.bar
    bar.come()
    assert bar.isVisible() and bar.y() >= 10 and bar.geometry().bottom() < sheet.height() - 10, (
        "it would run into the round corners"
    )
    bar.setValue(bar.maximum())
    pump()
    button = sheet.findChild(Button)
    assert button is not None
    assert QRect(QPoint(0, 0), sheet.size()).contains(button.mapTo(sheet, button.rect().bottomRight()))
    words.tell("Short.")
    pump()
    assert not sheet.page.bar.isVisible()


def test_it_comes_in_from_the_right_and_ends_at_the_top_right() -> None:
    sheet, _ = card()
    sheet.appear()
    room = (QGuiApplication.screenAt(QCursor.pos()) or sheet.screen()).availableGeometry()
    end = QPoint(room.right() + 1 - 16 - 380, room.top() + 16)
    seen = [(sheet.x(), sheet.windowOpacity())]
    assert seen[0][0] == end.x() + 24 and seen[0][1] < 0.1
    until(lambda: seen.append((sheet.x(), sheet.windowOpacity())) or not sheet._presence.moving)
    assert sheet.pos() == end and sheet.windowOpacity() == 1
    assert [x for x, _ in seen] == sorted((x for x, _ in seen), reverse=True)
    assert all(sheet.y() == end.y() for _ in seen), "along the line"
    sheet.appear()
    assert sheet.windowOpacity() == 1 and not sheet._presence.moving, "it does not come in twice"


def test_it_comes_to_the_screen_in_use(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[QPoint] = []

    class Second:
        availableGeometry = staticmethod(lambda: QRect(1440, 25, 1920, 1055))

    class Screens:
        @staticmethod
        def screenAt(at: QPoint) -> Second:  # noqa: N802
            asked.append(at)
            return Second()

    monkeypatch.setattr(ui_window, "QGuiApplication", Screens)
    sheet, _ = card()
    sheet.appear()
    until(lambda: not sheet._presence.moving)
    assert sheet.pos() == QPoint(1440 + 1920 - 16 - 380, 25 + 16)
    assert set(asked) == {QCursor.pos()}, "the one where the pointer is"


def test_it_fades_where_it_is() -> None:
    sheet, _ = card()
    sheet.appear()
    until(lambda: not sheet._presence.moving)
    at, gone = sheet.pos(), []
    sheet.leave(then=lambda: gone.append(True))
    until(lambda: bool(gone) or sheet.pos() != at)
    assert not sheet.isVisible() and sheet.pos() == at


def test_a_new_card_stops_the_old_one_from_leaving() -> None:
    sheet, words = card()
    sheet.appear()
    until(lambda: not sheet._presence.moving)
    sheet.leave()
    words.tell(LONG)
    sheet.appear()
    until(lambda: not sheet._presence.moving)
    assert sheet.isVisible() and sheet.windowOpacity() == 1


def test_with_less_motion_it_is_there_or_not(stillness: None) -> None:
    sheet, _ = card()
    sheet.appear()
    assert sheet.windowOpacity() == 1 and not sheet._presence.moving
    sheet.leave()
    assert not sheet.isVisible()


def test_it_does_not_take_the_keyboard_until_somebody_asks() -> None:
    window = shown(Text("Somebody types here"))
    until(window.isActiveWindow)
    sheet, _ = card()
    sheet.appear()
    pump(10)
    assert sheet.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert sheet.testAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow), (
        "macOS would hide it while another program is in front, which is always"
    )
    flags = sheet.windowFlags()
    assert flags & Qt.WindowType.WindowStaysOnTopHint and flags & Qt.WindowType.FramelessWindowHint
    raised: list[bool] = []
    sheet.raise_ = lambda: raised.append(True)  # type: ignore[method-assign]
    window.activateWindow()
    until(window.isActiveWindow)
    sheet.take_keyboard()
    until(sheet.isActiveWindow)
    assert isinstance(QApplication.focusWidget(), Button) and raised, "in front of everything"
    heard: list[bool] = []
    sheet.escaped.connect(lambda: heard.append(True))
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    assert heard == [True] and sheet.isVisible(), "what Escape means is up to the view"


@pytest.mark.parametrize(("kind", "palette"), [("day", DAY), ("night", NIGHT)])
def test_a_sheet_has_round_corners_and_nothing_around_them(kind: Any, palette: Any) -> None:
    sheet, _ = card()
    theme().show(kind)
    sheet.appear()
    image = picture(sheet)
    assert image.pixelColor(0, 0).alpha() == 0 and image.pixelColor(379, 0).alpha() == 0
    assert image.pixelColor(190, 8) == palette.sheet
    edge = palette.rule if kind == "night" else palette.sheet
    assert image.pixelColor(190, 0) == edge, "by night an edge, because nobody sees a shadow"
    corner = {image.pixelColor(x, y).alpha() for x in range(12) for y in range(12)}
    assert len(corner) > 4, "a round one, and smooth"


# -- a page -----------------------------------------------------------------


def long_page() -> tuple[QWidget, Page]:
    window = AppWindow("Test", (400, 300))
    page = Page(side=24, top=20, bottom=20)
    Column(window).put(page, takes_the_rest=True)
    for number in range(20):
        bar = Bar()
        bar.put(Button(f"Button {number}"))
        page.column.put(bar)
    window.show()
    window.activateWindow()
    pump()
    return window, page


def test_a_page_is_no_stop_for_the_keyboard() -> None:
    window, _ = long_page()
    order = chain(window)
    assert not [part for part in order if isinstance(part, QScrollArea)] and len(order) == 20


def test_a_page_is_as_wide_as_its_window_whatever_is_on_it() -> None:
    """There is no way to look to the right. What is too wide gives in, not the page around it."""

    window = AppWindow("Test", (400, 300))
    page = Page(side=24, top=20, bottom=20)
    Column(window).put(page, takes_the_rest=True)
    wide = QWidget()
    wide.setMinimumWidth(600)
    line = Rule()
    page.column.put(wide)
    page.column.put(line)
    window.show()
    pump()
    assert page.widget().width() == 400 and line.geometry().getRect()[0::2] == (24, 352)


def test_the_handle_shows_how_much_of_the_page_is_seen() -> None:
    window, page = long_page()
    for height in (300, 360, 480):
        window.resize(400, height)
        pump()
        page.bar.come()
        whole, handle = page.widget().height(), {point.y() for point in pixels(picture(page.bar), DAY.rule)}
        assert len(handle) == pytest.approx(height * height / whole, abs=8), f"at {height} px"
    seen = page.viewport().height()
    page.bar.setValue(page.bar.maximum())
    assert max(point.y() for point in pixels(picture(page.bar), DAY.rule)) > seen - 8
    assert window.childAt(window.width() - 5, 150) is page.bar, "nothing lies over it"


def test_the_bar_takes_nothing_from_the_page() -> None:
    window, page = long_page()
    page.bar.setValue(60)
    assert page.verticalScrollBar().value() == 60
    assert page.bar.isVisible() and page.widget().width() == window.width()
    page.verticalScrollBar().setValue(10)
    assert page.bar.value() == 10
    assert page.bar.singleStep() == page.verticalScrollBar().singleStep(), "the wheel goes as far over both"
    window.resize(400, 1200)
    pump()
    assert not page.bar.isVisible() and page.widget().width() == window.width()


def test_the_bar_is_there_only_while_somebody_scrolls(monkeypatch: pytest.MonkeyPatch) -> None:
    """And as long as the pointer is on it: it can be held and pulled."""

    window, page = long_page()
    assert not page.bar.isVisible(), "a page that nobody has moved has none"
    window.setFocus()
    QTest.keyClick(window, Qt.Key.Key_Down)
    assert page.bar.isVisible()
    monkeypatch.setattr(page.bar, "underMouse", lambda: True)
    page.bar._over.timeout.emit()
    assert page.bar.isVisible()
    monkeypatch.setattr(page.bar, "underMouse", lambda: False)
    until(lambda: not page.bar.isVisible())
    assert not page.bar._over.isActive(), "and then nothing runs any more"


def test_a_key_that_moved_the_page_was_wanted_and_any_other_was_not() -> None:
    """macOS makes a sound for a key that nobody wanted."""

    window, _ = long_page()
    window.setFocus()
    for key, wanted in ((Qt.Key.Key_Down, True), (Qt.Key.Key_F5, False)):
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(window, event)
        assert event.isAccepted() is wanted


def test_a_page_with_room_to_spare_has_no_handle() -> None:
    window, page = AppWindow("Test", (300, 200)), Page()
    Column(window).put(page, takes_the_rest=True)
    page.column.put(Text("One line"))
    window.show()
    pump()
    assert not page.bar.isVisible()


def test_a_page_tells_when_its_parts_have_moved_and_not_when_they_are_drawn() -> None:
    window, page, text = AppWindow("Test", (300, 200)), Page(), LiveText("One line")
    Column(window).put(page, takes_the_rest=True)
    page.column.put(text)
    window.show()
    pump()
    heard: list[bool] = []
    page.settled.connect(lambda: heard.append(True))
    page.viewport().update()
    pump()
    assert heard == []
    text.tell("Words that need two lines at this width, and more room than was there before")
    pump()
    assert heard


def test_the_paper_shows_through_a_page() -> None:
    window, _ = long_page()
    for palette, kind in ((DAY, "day"), (NIGHT, "night")):
        theme().show(kind)  # type: ignore[arg-type]
        assert picture(window).pixelColor(200, 150) == palette.paper
