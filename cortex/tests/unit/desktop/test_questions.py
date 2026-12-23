"""The questions every window is asked. Each of them finds what it asks about."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)

from cortex.apps.desktop_shell.theme.palette import theme
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.window import AppWindow, FloatingSheet
from cortex.tests.support.desktop import (
    assert_all_named,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    assert_quiet,
    assert_readable,
    assert_the_ring_crosses_no_words,
    pump,
    shown,
    until,
)

LONG = "Rewrite the section on failure models so that a reader who has never seen a fencing token"


def bar(*parts: QWidget) -> Bar:
    line = Bar()
    for part in parts:
        line.put(part)
    return line


def test_a_text_without_room_is_found() -> None:
    text = Text(LONG)
    window = shown(text)
    assert_nothing_clipped(window)
    text.setFixedHeight(text.height() - 4)
    pump()
    with pytest.raises(AssertionError, match="Rewrite the section"):
        assert_nothing_clipped(window)


@pytest.mark.parametrize("above", range(0, 200, 20))
def test_what_can_be_scrolled_to_is_there_and_what_is_covered_there_is_found(above: int) -> None:
    """A window that is lower than some of its texts, wherever they begin."""

    window, page = AppWindow("Test", (300, 120)), Page(side=24, top=20, bottom=20)
    Column(window).put(page, takes_the_rest=True)
    text, over = Text(LONG * 2, "title"), QWidget()
    page.column.put(text, above)
    page.column.put(Text("After it"), 100)
    window.show()
    pump()
    assert_nothing_clipped(window)
    assert_readable(window)
    over.setParent(text)
    over.setAutoFillBackground(True)
    over.setGeometry(0, text.height() - 60, 200, 30)
    over.show()
    with pytest.raises(AssertionError, match="something lies over"):
        assert_readable(window)


def test_the_edge_of_a_sheet_does_not_lie_over_the_words_that_scroll_across_it() -> None:
    theme().show("night")
    sheet, above = FloatingSheet("Test"), QWidget()
    above.setFixedHeight(2000)
    for part in (above, Text("the page goes on under it", "body", "ink_3"), Text(LONG, "title")):
        sheet.column.put(part)
    sheet.appear()
    until(lambda: sheet.windowOpacity() == 1)
    for tops in range(16):
        above.setFixedHeight(sheet.height() - 20 - tops)
        sheet.fit()
        pump()
        assert_readable(sheet)


def test_a_text_that_was_cut_and_cannot_be_read_is_found() -> None:
    text = Text(LONG, "row", most=1)
    window = shown(text)
    assert_nothing_clipped(window)
    text.setToolTip("")
    with pytest.raises(AssertionError, match="cut"):
        assert_nothing_clipped(window)


def test_a_button_without_room_is_found() -> None:
    button = Button("Close five tabs")
    window = shown(bar(button))
    button.setFixedWidth(40)
    pump()
    with pytest.raises(AssertionError, match="Close five tabs"):
        assert_nothing_clipped(window)


def test_a_part_that_reaches_out_of_the_window_is_found() -> None:
    window = shown(Text("Short"))
    stray = Text("Stray")
    stray.setParent(window)
    stray.setGeometry(380, 10, 60, 19)
    stray.show()
    with pytest.raises(AssertionError, match="reaches out"):
        assert_nothing_clipped(window)


def test_a_page_wider_than_its_window_is_found() -> None:
    """Longer is what a page is for. To the right nobody can look."""

    area, content = QScrollArea(), QLabel("Words")
    area.setWidget(content)
    window = shown(area, height=200)
    content.resize(area.viewport().width(), 900)
    assert_nothing_clipped(window)
    content.resize(area.viewport().width() + 40, 900)
    with pytest.raises(AssertionError, match="'Words' .* reaches out"):
        assert_nothing_clipped(window)


def test_two_highlights_and_two_main_buttons_are_found() -> None:
    assert_quiet(shown(bar(Button("Undo all", "marked"), Button("Do both", "main"))))
    with pytest.raises(AssertionError, match="2 highlights"):
        assert_quiet(shown(bar(Button("Undo", "marked"), Button("Undo all", "marked"))))
    with pytest.raises(AssertionError, match="several main buttons"):
        assert_quiet(shown(bar(Button("Do both", "main"), Button("Pause", "main"))))


def test_a_control_without_a_name_is_found() -> None:
    switch = Switch()
    window = shown(bar(switch))
    with pytest.raises(AssertionError, match="Switch .* has no name"):
        assert_all_named(window)
    switch.setAccessibleName("Goals")
    assert_all_named(window)


def test_a_name_that_is_never_read_out_is_found() -> None:
    plain = QWidget()
    plain.setFixedSize(20, 20)
    plain.setAccessibleName("A picture of the day")
    with pytest.raises(AssertionError, match="never read out"):
        assert_all_named(shown(plain))


def test_a_way_against_the_page_is_found() -> None:
    assert_order_follows_the_page(shown(bar(Button("One"), Button("Two")), bar(Button("Three"))))
    held, below, above = QWidget(), Button("Below"), Button("Above")
    grid = QGridLayout(held)
    grid.addWidget(below, 1, 0)
    grid.addWidget(above, 0, 0)
    with pytest.raises(AssertionError, match="from 'Below' back to 'Above'"):
        assert_order_follows_the_page(shown(held))


def test_what_tab_never_reaches_is_found() -> None:
    """A field for several lines keeps the key for itself, and nobody gets past it."""

    notes = QPlainTextEdit()
    notes.setAccessibleName("Notes")
    with pytest.raises(AssertionError, match=r"never comes to \['After'\]"):
        assert_order_follows_the_page(shown(notes, bar(Button("After")), height=300))


def test_a_ring_that_would_cross_words_is_found() -> None:
    assert_the_ring_crosses_no_words(shown(Text("gypsy"), bar(Button("Unlink", "main"))))
    held = QWidget()
    close = Column(held)
    close.put(Text("gypsy"))
    close.put(bar(Button("Unlink", "main")))
    with pytest.raises(AssertionError, match="around 'Unlink' runs through 'gypsy'"):
        assert_the_ring_crosses_no_words(shown(held))


def test_words_behind_the_end_of_a_page_are_not_where_a_ring_is() -> None:
    page = Page()
    page.setFixedHeight(40)
    for _ in range(6):
        page.column.put(Text("gypsy"))
    assert_the_ring_crosses_no_words(shown(page, bar(Button("Unlink", "main"))))


def test_a_stop_at_a_scroll_area_is_found() -> None:
    area = QScrollArea()
    area.setFixedHeight(50)
    area.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    with pytest.raises(AssertionError, match="no place to stop"):
        assert_order_follows_the_page(shown(area, bar(Button("After"))))


def test_pale_words_are_found() -> None:
    assert_readable(shown(Text("Three hours ago", "small", "ink_3")))
    with pytest.raises(AssertionError, match="Three hours ago"):
        assert_readable(shown(Text("Three hours ago", "small", "lane")))


def test_a_foreign_button_is_asked_too() -> None:
    """Whatever a window is built from, a button of Qt's own must have room and a name."""

    button = QPushButton("")
    button.setFixedSize(10, 10)
    window = shown(button)
    with pytest.raises(AssertionError):
        assert_nothing_clipped(window)
    with pytest.raises(AssertionError, match="has no name"):
        assert_all_named(window)
