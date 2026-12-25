"""Below one another and beside one another."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Bar, Beside, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.mark import Brand
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.tests.support.desktop import assert_nothing_clipped, pump


def column(width: int = 400, height: int = 400, **more: int) -> tuple[AppWindow, Column]:
    window = AppWindow("Test", (width, height), (1, 1))
    return window, Column(window, **more)


def test_a_gap_goes_with_the_part_it_belongs_to() -> None:
    window, below = column(side=24, top=20)
    one, two, three = Text("one"), Text("two"), Text("three")
    below.put(one)
    below.put(two, 30)
    below.put(three, 10)
    window.show()
    pump()
    assert [part.y() for part in (one, two, three)] == [20, 20 + 19 + 30, 20 + 19 + 30 + 19 + 10]
    present(two, False)
    pump()
    assert three.y() == 20 + 19 + 10, "a hidden part leaves a hole"
    present(two, True)
    pump()
    assert three.y() == 20 + 19 + 30 + 19 + 10


def test_letters_that_hang_below_the_line_push_nothing_down() -> None:
    """Gaps count from line to line. The tails have their room, and it reaches into the gap."""

    places = []
    for words in ("no more on now", "guy jumping by"):
        window, below = column()
        first, second = Text(words, "lead"), Text("what follows")
        below.put(first)
        below.put(second, 12)
        window.show()
        pump()
        places.append((second.y(), below.heightForWidth(400)))
    assert places[0] == places[1] and first.height() > 38


def test_a_part_that_may_not_be_wider_has_the_height_that_it_needs_then() -> None:
    window, below = column(width=800)
    words, narrow = Text("a sentence of some length " * 6), QWidget()
    Column(narrow).put(words)
    narrow.setMaximumWidth(200)
    follows = Text("what follows")
    below.put(narrow)
    below.put(follows, 12)
    window.show()
    pump()
    assert narrow.width() == 200 and narrow.x() == 0
    assert words.height() == words.heightForWidth(200) and follows.y() > words.height()
    assert_nothing_clipped(window)


def test_a_part_may_run_to_the_edge() -> None:
    window, below = column(side=24)
    inside, across = Text("inside"), QWidget()
    across.setFixedHeight(10)
    below.put(inside)
    below.put(across, side=0)
    window.show()
    pump()
    assert (inside.x(), inside.width()) == (24, 352) and (across.x(), across.width()) == (0, 400)


def test_a_whole_column_may_stand_further_in() -> None:
    """What is in it then has less room, and needs more lines."""

    window, below = column()
    words = Text("Six words that need two lines, and they are all here.")
    below.put(words)
    below.setContentsMargins(150, 20, 50, 10)
    window.show()
    pump()
    assert (words.x(), words.y(), words.width()) == (150, 20, 200)
    assert words.height() == words.heightForWidth(200) > words.heightForWidth(400)
    assert below.heightForWidth(400) == 20 + words.height() + 10
    assert below.sizeHint().width() == 150 + words.sizeHint().width() + 50
    assert below.minimumSize().width() == 150 + words.minimumSizeHint().width() + 50


def test_what_follows_a_push_stands_at_the_bottom() -> None:
    window, below = column(bottom=20)
    top, foot = Text("top"), Text("foot")
    below.put(top)
    below.push()
    below.put(foot)
    window.show()
    pump()
    assert top.y() == 0 and foot.geometry().bottom() == 400 - 20 - 1
    window.resize(400, 300)
    pump()
    assert foot.geometry().bottom() == 300 - 20 - 1


def test_a_page_takes_the_rest_and_never_more() -> None:
    window, below = column()
    head, page, foot = Text("head"), Page(), Text("foot")
    for number in range(50):
        page.column.put(Text(f"line {number}"))
    below.put(head)
    below.put(page, takes_the_rest=True)
    below.put(foot)
    window.show()
    pump()
    assert head.height() + page.height() + foot.height() == 400
    assert foot.geometry().bottom() == 399


def in_a_bar(width: int, *parts: QWidget, far: QWidget | None = None) -> AppWindow:
    window, below = column(width)
    bar = Bar()
    for part in parts:
        bar.put(part)
    if far is not None:
        bar.put(far, far=True)
    below.put(bar)
    window.show()
    pump()
    return window


def test_everything_in_a_bar_stands_on_one_line() -> None:
    parts = [Brand("Cortex"), Button("Undo both", "marked"), Text("until 15:32"), Button("Got it")]
    window = in_a_bar(600, *parts, Text("5 h 38", "title"), far=Switch())
    lines = {part.mapTo(window, QPoint(0, 0)).y() + part.baseline for part in parts}
    assert len(lines) == 1
    assert_nothing_clipped(window)


def test_the_far_part_stands_at_the_end() -> None:
    main, why = Button("Do both", "main"), Button("Why this?")
    window = in_a_bar(400, main, far=why)
    assert window.width() == 400 and main.x() == 0 and why.geometry().right() == 399
    bar = window.layout().itemAt(0).layout()
    assert bar.geometry().getRect() == (0, 0, 400, 30), "a layout can say where it is"


def test_a_field_takes_the_room_beside_a_button() -> None:
    code, link = Field("Code"), Button("Link")
    window = in_a_bar(400, code, far=link)
    assert code.width() == window.width() - 18 - link.width() and link.geometry().right() == 399


def test_what_is_made_of_parts_grows_only_if_one_of_them_can() -> None:
    places, note, words = Places(["Today", "Days"], "Places", across=True), QWidget(), Text("Saved a moment ago")
    Column(note).put(words)
    window = in_a_bar(400, Brand("Cortex"), note, far=places)
    assert places.geometry().right() == window.width() - 1 and places.width() == places.sizeHint().width()
    assert note.width() == words.sizeHint().width()


def test_what_finds_no_room_goes_to_the_next_line() -> None:
    buttons = [Button("Do all of it", "main"), Button("Not now, perhaps later"), Button("Why do you say this?")]
    window = in_a_bar(260, *buttons)
    assert [button.y() for button in buttons] == [0, 0, 34]
    assert_nothing_clipped(window)
    window.resize(600, 400)
    pump()
    assert {button.y() for button in buttons} == {0}


def test_a_long_note_breaks_inside_its_line() -> None:
    note = Text("VS Code isn’t connected, and neither is the browser on the other Mac.")
    window = in_a_bar(200, note, Button("Not now"))
    assert note.width() == 200 and note.height() > 19
    assert_nothing_clipped(window)


def test_words_stand_in_the_middle_of_what_is_higher_beside_them() -> None:
    window, below = column()
    box, words, button = QWidget(), Text("Sounds"), Button("Choose another")
    beside = Beside(box, words, button)
    below.put(box)
    window.show()
    pump()
    assert box.height() == button.height() == 30, "it adds no margins of its own"
    assert abs(words.geometry().center().y() - button.geometry().center().y()) <= 1
    for layout, part in ((below, window), (beside, box)):
        assert layout.geometry() == part.rect(), "a layout can say where it is"


@pytest.mark.parametrize("make", [Column, Bar])
def test_a_part_that_is_added_counts_at_once(make: type[Column] | type[Bar]) -> None:
    """Whoever asks for the height next may not wait until Qt has told everybody."""

    window, below = column(300)
    inner = make()
    inner.put(Text("one"))
    below.put(inner)
    window.show()
    pump()
    before, wide = below.heightForWidth(300), inner.sizeHint().width()
    inner.put(Text("Words that need two lines at this width, and more room than was there before"))
    assert below.heightForWidth(300) > before and inner.sizeHint().width() > wide
    if isinstance(inner, Column):
        inner.set_parts([Text("one")])
        assert below.heightForWidth(300) == before


def test_parts_can_be_deleted() -> None:
    window, below = column()
    keep, go = Text("keep"), Text("go")
    below.put(go)
    below.put(keep, 10)
    window.show()
    go.deleteLater()
    pump()
    assert below.count() == 1 and keep.y() == 10


def nested(rows: int, asked: list[int]) -> tuple[AppWindow, list[LiveText]]:
    """Texts three layouts deep, as in a page of settings, that write down when they are asked."""

    class Asked(LiveText):
        def heightForWidth(self, width: int) -> int:  # noqa: N802
            asked.append(width)
            return super().heightForWidth(width)

    window, below = column(400, 600)
    texts = []
    for _ in range(rows):
        text, box, inner = Asked("What it is about"), QWidget(), Column()
        inner.put(Text("Goals"))
        inner.put(text)
        Beside(box, inner, Switch())
        below.put(box)
        texts.append(text)
    window.show()
    pump()
    return window, texts


def test_a_part_is_asked_for_its_height_a_few_times_and_not_thousands() -> None:
    """Every layout asks those inside it. Unless it remembers, each level asks again for all of them."""

    asked: list[int] = []
    window, _ = nested(10, asked)
    asked.clear()
    window.resize(500, 600)
    pump()
    assert 0 < len(asked) <= 10 * 4


def test_what_a_layout_remembers_ends_with_the_next_change() -> None:
    window, texts = nested(3, [])
    whole = window.layout()
    before, high = [text.mapTo(window, QPoint(0, 0)).y() for text in texts], whole.heightForWidth(400)
    texts[0].setText("A sentence that needs more than a single line at this width, and says a good deal about it.")
    at_once = whole.heightForWidth(400), whole.sizeHint().width(), whole.minimumSize().height()
    pump()
    assert at_once == (whole.heightForWidth(400), whole.sizeHint().width(), whole.minimumSize().height())
    assert at_once[0] > high, "whoever asks right after a change is told the new height"
    after = [text.mapTo(window, QPoint(0, 0)).y() for text in texts]
    more = texts[0].height() - texts[1].height()
    assert more >= 19 and [there - here for here, there in zip(before, after, strict=True)] == [0, more, more]
    assert_nothing_clipped(window)
