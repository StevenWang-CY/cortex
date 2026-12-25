"""Rows, settings, and what a page says when something is up."""

from __future__ import annotations

import time
from typing import Literal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QColor
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.rows import Entries, Item, Row
from cortex.apps.desktop_shell.ui.rule import Rule
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.stops import COLUMN
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Marked, Text
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    assert_readable,
    chain,
    counted,
    highlights,
    picture,
    pixels,
    place,
    plain,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read

PAPER = Item("paper", "Time, Clocks, and the Ordering of Events in a Distributed System", "page 8 of 24")
FILE = Item("file", "test_parser.py, line 212", "Mac Studio")
AWAY = Item("away", "notes.md", "no editor on this Mac", opens=False)


# -- rows -------------------------------------------------------------------


def test_a_row_tells_which_one_was_picked() -> None:
    rows = Entries()
    heard: list[str] = []
    rows.picked.connect(lambda which: heard.append(which))
    window = shown(rows)
    rows.set_items([FILE, PAPER, AWAY])
    window.resize(400, 200)
    pump()
    QTest.mouseClick(rows.entries[1], Qt.MouseButton.LeftButton)
    QTest.mouseClick(rows.entries[2], Qt.MouseButton.LeftButton)
    assert heard == ["paper"], "what cannot be opened here is only named"
    assert spoken(rows.entries[2]) == "notes.md, no editor on this Mac"
    assert rows.entries[2] not in chain(window)
    assert plain(rows.entries[1].toolTip()) == f"{PAPER.title}, {PAPER.detail}"
    assert not rows.entries[0].toolTip(), "there is nothing more to say"


@pytest.mark.parametrize("width", [280, 400, 900])
def test_a_long_detail_leaves_the_title_its_room(width: int) -> None:
    detail = "on the Mac in the office, where no editor has been connected since the day before yesterday"
    rows = Entries()
    rows.set_items([Item("a", "notes.md", detail), Item("b", PAPER.title, detail)])
    window = shown(rows, width=width)
    assert_nothing_clipped(window)
    assert_readable(window)
    for entry in rows.entries:
        title, note = (one for one in read(window) if one.part is entry)
        assert title.box.right() + 10 < note.box.left(), "they stand beside one another"
        assert title.words.startswith(entry.item.title[:8]), "and both say something"
    assert plain(rows.entries[1].toolTip()) == f"{PAPER.title}, {detail}"


def test_what_comes_to_the_top_of_a_list_is_also_read_out_first() -> None:
    """Whoever listens hears the rows in the order in which they stand."""

    rows, others = Entries(), Item("mail", "Letter to Anna", "Mac Studio")
    shown(rows)
    for items in ([FILE, PAPER], [AWAY, FILE, PAPER], [AWAY, others, PAPER], [PAPER, AWAY]):
        rows.set_items(items)
        pump()
        told = QAccessible.queryAccessibleInterface(rows)
        heard = [told.child(at).text(QAccessible.Text.Name) for at in range(told.childCount())]
        assert heard == [f"{item.title}, {item.detail}" for item in items]


def test_a_list_keeps_what_stays_and_the_keyboard_on_it() -> None:
    rows = Entries()
    rows.set_items([FILE, PAPER])
    window = shown(rows)
    kept = rows.entries[1]
    kept.setFocus()
    gone = rows.entries[0]
    rows.set_items([PAPER, AWAY])
    assert not gone.isVisible(), "at once, or it would lie under the others for a moment"
    pump()
    assert rows.entries[0] is kept and kept.hasFocus() and kept.y() == 0
    assert len(rows.children()) == 3, "the layout and two entries: a list told often does not grow"
    with counted() as count:
        rows.set_items([PAPER, AWAY])
        pump()
    assert (count.paints, count.layouts) == (0, 0), "the same again is no news"
    rows.set_items([])
    pump()
    assert not rows.isVisible() and window.isVisible()


def test_a_list_that_was_never_filled_takes_no_room() -> None:
    above, below = Text("above"), Text("below")
    shown(above, Entries(), below)
    assert below.y() == above.y() + above.height() + 16


def test_the_first_hairline_is_the_edge_of_the_list() -> None:
    rows = Entries()
    rows.set_items([FILE, PAPER])
    shown(rows)
    image = picture(rows)
    assert image.pixelColor(200, rows.entries[0].y()) == DAY.rule
    assert image.pixelColor(200, rows.entries[1].y()) == DAY.rule_2


def test_the_detail_stands_on_the_line_of_the_title() -> None:
    rows = Entries()
    rows.set_items([Item("a", "MMM", "MMM")])
    window = shown(rows)
    title, detail = read(window)
    assert title.box.bottom() == detail.box.bottom() and detail.box.height() < title.box.height()
    assert detail.box.right() >= rows.entries[0].width() - 2, "and at the edge"


def test_what_can_be_chosen_has_a_ring_before_it_that_fills() -> None:
    """As on the card. Its title begins where the text of a step does, and nothing else moves."""

    seen = []
    for chosen in (None, False, True):
        rows = Entries()
        rows.set_items([Item("a", "MMM", "nnn", chosen=chosen)])
        title, detail = read(shown(rows))
        ring = picture(rows).copy(0, 2, 10, rows.height() - 2)
        seen.append((title.box.left(), detail.box.right(), rows.height(), len(pixels(ring, DAY.ink))))
        if chosen is not None:
            middle = picture(rows).pixelColor(4, title.box.center().y() + 1)
            assert middle == (DAY.ink if chosen else DAY.paper)
    plain_row, empty, full = seen
    assert empty[3] < full[3]
    assert empty[:3] == full[:3] and empty[0] == plain_row[0] + COLUMN and empty[1:3] == plain_row[1:3]


def test_what_was_chosen_says_so_in_ink() -> None:
    inks = []
    for chosen in (False, True):
        rows = Entries()
        rows.set_items([Item("a", "MMM", "nnn", chosen=chosen)])
        _, detail = read(shown(rows))
        inks.append(bool(pixels(picture(rows).copy(detail.box), DAY.ink)))
    assert inks == [False, True]


def test_under_the_pointer_a_title_is_underlined_if_it_can_be_opened() -> None:
    rows = Entries()
    rows.set_items([Item("a", "MMM"), Item("b", "MMM", opens=False)])
    shown(rows)
    foot = 1 + 9 + face("row").baseline + 3
    seen = []
    for entry in rows.entries:
        before = picture(entry).pixelColor(1, foot)
        entry.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
        entry.update()
        seen.append((before, picture(entry).pixelColor(1, foot)))
    assert seen == [(DAY.paper, DAY.ink), (DAY.paper, DAY.paper)]


# -- settings ---------------------------------------------------------------


def test_a_setting_names_its_control_and_explains_it() -> None:
    switch = Switch(True)
    row = Row("Goals", "Shared with your other Macs.", switch)
    window = shown(row)
    assert spoken(switch) == "Goals"
    found = QAccessible.queryAccessibleInterface(switch)
    assert found.text(QAccessible.Text.Help) == "Shared with your other Macs."
    row.set_help("Kept on this Mac, because the other one is out of touch and nobody knows for how long.")
    window.resize(400, window.layout().heightForWidth(400))
    pump()
    assert found.text(QAccessible.Text.Help).startswith("Kept on this Mac")
    assert_nothing_clipped(window)


def test_buttons_with_the_same_word_have_names_of_their_own() -> None:
    unlink = Button("Unlink")
    often = Ask("4 an hour", "How many in an hour", [("2", 2)])
    shown(Row("Mac Studio", "Last here at 14:02", unlink, role="head"), Row("At most", "", often))
    assert spoken(unlink) == "Mac Studio, Unlink" and spoken(often.button) == "At most, 4 an hour"
    often.button.setText("6 an hour")
    unlink.set_busy(True, "Unlinking…")
    unlink.notice()
    assert spoken(often.button) == "At most, 6 an hour" and spoken(unlink) == "Mac Studio, Unlinking…"
    connect = Button("Connect Chrome")
    connect.set_about("Chrome isn’t connected.")
    assert spoken(connect) == "Chrome isn’t connected, Connect Chrome"


def test_words_beside_a_title_speak_for_themselves() -> None:
    fact = Text("your face, while Cortex is running", "body", "ink_3")
    row = Row("Sees", "", fact, role="row")
    window = shown(row)
    assert spoken(fact) == "your face, while Cortex is running"
    beside, title = place(fact, window), place(row.title, window)
    assert beside.right() == window.width() - 24 - 1
    assert beside.top() + fact.baseline == title.top() + row.title.baseline


def test_what_stands_beside_a_title_stands_on_its_line() -> None:
    """Letters of three sizes, and all their feet at one height."""

    row = Row("HHH", "", Text("HHH", "body", "ink_3"), role="head", marked="HHH")
    window = shown(row)
    feet = {one.box.translated(place(one.part, window).topLeft()).bottom() for one in read(window)}
    assert len(read(window)) == 3 and len(feet) == 1


def test_a_hairline_stands_above_every_setting() -> None:
    first, second = Row("Goals", "", Switch(True)), Row("Sounds", "", Switch(True))
    shown(first, second)
    for row in (first, second):
        image = picture(row)
        assert {image.pixelColor(x, 0).rgb() for x in range(image.width())} == {DAY.rule_2.rgb()}
        assert image.pixelColor(200, 1) == DAY.paper


@pytest.mark.parametrize(("kind", "colour"), [("edge", DAY.rule), ("row", DAY.rule_2)])
def test_a_rule_is_one_pixel_from_edge_to_edge(kind: Literal["edge", "row"], colour: QColor) -> None:
    rule = Rule(kind)
    window = shown(rule, height=60)
    at, image = place(rule, window), picture(window)
    assert at.getRect() == (24, 20, 352, 1)
    assert {image.pixelColor(x, 20).rgb() for x in range(24, 376)} == {colour.rgb()}


def test_the_highlighter_is_behind_whole_words_on_the_line_of_the_title() -> None:
    row = Row("MacBook Pro", "This Mac", role="head", marked="you are here")
    window = shown(row)
    here = row.findChild(Marked)
    assert here is not None and highlights(window) == [here]
    ink, high = picture(here), here.height()
    ends = [*range(1, 6), *range(here.width() - 6, here.width() - 1)]
    assert {ink.pixelColor(x, y).rgb() for x in ends for y in range(2, high - 2)} == {DAY.mark.rgb()}, (
        "the highlighter begins before the words and ends after them"
    )
    assert_nothing_clipped(window)
    assert_readable(window)


# -- when something is up ---------------------------------------------------


def test_a_notice_has_a_place_and_covers_nothing() -> None:
    notice, below = Notice(), Text("The page")
    heard: list[bool] = []
    notice.acted.connect(lambda: heard.append(True))
    window = shown(notice, below, height=200)
    top = below.y()
    notice.tell("Cortex can’t reach the other Mac. What you change waits here until then.", "Try again")
    pump()
    assert below.y() >= top + notice.height() and not notice.geometry().intersects(below.geometry())
    image = picture(notice)
    assert [y for y in range(image.height()) if image.pixelColor(200, y) == DAY.rule] == [0, image.height() - 1]
    assert_nothing_clipped(window)
    QTest.mouseClick(notice.button, Qt.MouseButton.LeftButton)
    assert heard == [True]
    notice.clear()
    pump()
    assert below.y() == top


def test_a_passing_notice_goes_by_itself() -> None:
    notice = Notice()
    shown(notice)
    notice.tell("Saved.", for_ms=30)
    assert notice.isVisible() and not notice.button.isVisible()
    until(lambda: not notice.isVisible())
    with counted() as count:
        time.sleep(0.06)
        pump()
    assert count.timers == 0, "once it has gone nothing waits any more"
    notice.tell("Saved.", for_ms=30)
    notice.tell("Not saved.")
    time.sleep(0.06)
    pump()
    assert notice.isVisible(), "the second word stays until it is cleared"


def test_a_state_says_what_to_press_only_if_something_helps() -> None:
    state = StateView("One moment.")
    heard: list[bool] = []
    state.acted.connect(lambda: heard.append(True))
    window = shown(state, height=200)
    assert not state.button.isVisible() and not state.detail.isVisible()
    state.tell("Cortex isn’t running on this Mac.", "Your day so far is safe.", "Start Cortex")
    pump()
    assert_nothing_clipped(window)
    QTest.mouseClick(state.button, Qt.MouseButton.LeftButton)
    assert heard == [True]
