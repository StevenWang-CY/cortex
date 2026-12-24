"""The day under the stops of the first run: one picture that learns one sign at each of them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui.timetable import LOOKS
from cortex.apps.desktop_shell.views.setup.example import LEAN, LINE, RING, STEP, WEIGHT, example
from cortex.apps.desktop_shell.views.setup.line import ExampleLine
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.programs import NOT_THERE, OneMac
from cortex.services.presentation.words import Calendar
from cortex.tests.support.desktop import picture, pixels, place, pump, shown, spoken, until
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.at_rest import assert_at_rest_for_a_while
from cortex.tests.unit.desktop.days_daemon import BERLIN, CALENDAR
from cortex.tests.unit.desktop.first_day import NAMES, Day

STOPS = range(5)
SEEN = FirstLook.KEY
"""Whoever has this in what is kept has had the first look."""


def line(width: int = 820, *, first: bool = False, calendar: Callable[[], Calendar] = lambda: CALENDAR) -> ExampleLine:
    made = ExampleLine(238, FirstLook({} if first else {SEEN: "an example"}), calendar)
    window = shown()
    window.resize(width, ExampleLine.HEIGHT)
    made.setParent(window)
    made.setGeometry(0, 0, width, ExampleLine.HEIGHT)
    made.show_at(LINE)
    made.show()
    pump()
    return made


def words_on(drawn: ExampleLine) -> dict[str, QRect]:
    """All words on the drawing but the hours and the names of the Macs."""

    names = {lane.label for lane in example(LEAN).table.lanes}
    seen = {one.words: one.box for one in read(drawn.window())}
    return {words: box for words, box in seen.items() if box.top() > 20 and words not in names}


# -- one sign at each stop --------------------------------------------------


def test_it_is_the_same_day_at_every_stop_and_each_adds_one_sign() -> None:
    tables = [example(stop).table for stop in STOPS]
    assert len({tuple((stroke.start, stroke.end) for stroke in table.strokes) for table in tables}) == 1
    assert [any(stroke.weight for stroke in table.strokes) for table in tables] == [stop >= WEIGHT for stop in STOPS]
    assert [bool(table.underlined) for table in tables] == [stop >= WEIGHT for stop in STOPS]
    assert [bool(table.marks) for table in tables] == [stop >= RING for stop in STOPS]
    assert [len(table.lanes) for table in tables] == [1, 1, 1, 1, 2]
    assert {stroke.lane for stroke in tables[LEAN].strokes} == {0, 1}
    assert all(table.now is None for table in tables), "it is nobody's present"


@pytest.mark.parametrize("stop", STOPS)
def test_what_is_new_is_named_on_the_drawing_and_to_those_who_listen(stop: int) -> None:
    drawn = line()
    drawn.show_at(stop)
    assert [*words_on(drawn)] == [said.words for said in example(stop).says]
    said = {
        LINE: "The line is where you were at your Mac, and it stops where you were away.",
        WEIGHT: "one thing, for more than two hours. Before noon it is underlined: that was hard going.",
        RING: "What was hard going was the same error. There is a ring at noon: Cortex spoke.",
        STEP: "It offered a page that explains the error.",
        LEAN: "There are two Macs now.",
    }
    assert spoken(drawn).startswith("An example of a day. ") and said[stop] in spoken(drawn)


def test_the_words_stand_with_what_they_are_about() -> None:
    drawn = line()
    table, (left, right) = drawn._table, drawn.drawing().hours

    def x(moment: int) -> float:
        return left + (moment - table.start) / (table.end - table.start) * (right - left)

    strokes = [(x(stroke.start), x(stroke.end)) for stroke in table.strokes]
    seen = words_on(drawn)
    assert abs(seen["you were here"].left() - strokes[0][0]) <= 2
    gap = (strokes[1][1] + strokes[2][0]) / 2
    assert abs(seen["you were away"].center().x() - gap) <= 2, "in the middle under the time without a line"
    drawn.show_at(WEIGHT)
    [(begin, _, _, _)], seen = drawn.drawing().underlined, words_on(drawn)
    assert abs(seen["hard going"].left() - begin) <= 2
    assert abs(seen["one thing, for more than two hours"].left() - strokes[3][0]) <= 2
    drawn.show_at(RING)
    [(at, _)], box = drawn.drawing().marks, words_on(drawn)["Cortex spoke"]
    assert 4 < box.left() - at - LOOKS["page"].ring < 12 and box.bottom() < 62, "right beside the ring"
    assert abs(words_on(drawn)["the same error"].left() - begin) <= 2, "under what is underlined"
    drawn.show_at(STEP)
    assert abs(words_on(drawn)["a page that explains it"].left() - box.left()) <= 2, "in the place of the ring's own"
    drawn.show_at(LEAN)
    (_, there, over, _), *_ = drawn.drawing().lines
    box = words_on(drawn)["you changed Macs"]
    assert there[1] < box.center().y() < over[1] and there[0] < box.left() < over[0] + 20


@pytest.mark.parametrize("hours24", [True, False])
@pytest.mark.parametrize("stop", STOPS)
def test_on_it_no_words_touch_each_other_at_any_width(stop: int, hours24: bool) -> None:
    for width in (ExampleLine.LEAST, 760, 820, 1100, 1700):
        drawn = line(width, calendar=lambda: Calendar(BERLIN, hours24))
        drawn.show_at(stop)
        boxes = [one.box for one in read(drawn.window())]
        assert len(boxes) == 6 + len(example(stop).table.lanes) + len(example(stop).says), width
        assert all(box.left() >= 0 and box.right() < width for box in boxes)
        for index, box in enumerate(boxes):
            assert not any(box.adjusted(-6, 0, 6, 0).intersects(other) for other in boxes[index + 1:]), width


def test_the_hours_are_written_as_this_mac_writes_them() -> None:
    drawn = line(calendar=lambda: Calendar(BERLIN, hours24=False))
    drawn.show_at(LEAN)
    assert [label for _, label in drawn.drawing().ticks] == ["8 am", "10 am", "noon", "2 pm", "4 pm", "6 pm"]


def test_the_name_of_a_mac_stands_under_those_of_the_stops(tmp_path: Path) -> None:
    """And the hours begin where the words of the page do. Nothing of that moves when another comes."""

    day = Day(tmp_path)
    seen = {one.words: one for one in read(day.window)}
    left = {words: one.box.translated(one.part.mapTo(day.window, one.part.rect().topLeft())).left() for words, one in seen.items()}
    ring = day.window.route.mapTo(day.window, day.window.route.rect().topLeft()).x()
    assert abs(left["This Mac"] - ring) <= 3
    first = place(day.window.stops[0].first_line, day.window).left()
    assert day.window.example.drawing().hours[0] == first == 238
    before = day.window.example.drawing()
    day.go_to("Another Mac")
    after = day.window.example.drawing()
    assert (after.begin, after.hours, after.lanes[0]) == (before.begin, before.hours, before.lanes[0])


# -- movement ---------------------------------------------------------------


def test_what_is_new_draws_itself_along_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    drawn = line()
    before = picture(drawn)
    drawn.show_at(LEAN)
    until(lambda: 0.5 < drawn._comes.at < 0.95)
    front = round(drawn._begin + (drawn.width() - drawn._begin) * drawn._comes.at)
    now = drawn.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    until(lambda: not drawn._comes.moving)
    after = picture(drawn)
    scale = round(now.width() / drawn.width())
    behind = QRect(0, 0, (front - 30) * scale, now.height())
    ahead = QRect((front + 90) * scale, 0, now.width(), now.height())
    assert now.copy(behind) == after.copy(behind) != before.copy(behind), "the new is where the line has come to"
    assert now.copy(ahead) == before.copy(ahead) != after.copy(ahead), "and the old is still there before it"


def test_it_goes_forward_with_a_movement_and_back_without_one() -> None:
    drawn = line()
    for stop in (WEIGHT, RING, STEP, LEAN):
        drawn.show_at(stop)
        assert drawn._comes.moving
        until(lambda: not drawn._comes.moving)
        assert_at_rest_for_a_while(drawn)
    for stop in (STEP, LINE):
        drawn.show_at(stop)
        assert not drawn._comes.moving and [*words_on(drawn)] == [said.words for said in example(stop).says]


def test_with_less_motion_it_changes_at_once(stillness: None) -> None:
    drawn = line(first=True)
    assert "you were here" in words_on(drawn)
    drawn.show_at(LEAN)
    assert not drawn._comes.moving and "you changed Macs" in words_on(drawn)


def test_the_first_line_draws_itself_when_the_window_opens_and_then_never_again() -> None:
    drawn = line(first=True)
    assert drawn._comes.moving
    until(lambda: not drawn._comes.moving)
    whole = len(pixels(picture(drawn), DAY.ink))
    assert whole > 1000
    drawn.hide()
    drawn.show()
    pump()
    assert not drawn._comes.moving


def test_a_window_that_is_made_wider_meanwhile_shows_all_that_is_new_at_once() -> None:
    """Half of the old picture would be at the wrong places."""

    drawn = line()
    drawn.show_at(LEAN)
    until(lambda: drawn._comes.at > 0.1)
    drawn.window().resize(1000, ExampleLine.HEIGHT)
    drawn.setGeometry(0, 0, 1000, ExampleLine.HEIGHT)
    assert drawn._comes.moving
    meanwhile = drawn.grab().toImage()
    until(lambda: not drawn._comes.moving)
    assert meanwhile == drawn.grab().toImage()


# -- its place in the window ------------------------------------------------


def test_it_is_there_at_every_stop_and_always_at_the_same_place(tmp_path: Path) -> None:
    day = Day(tmp_path)
    at = place(day.window.example, day.window)
    assert (at.left(), at.width(), at.height()) == (0, day.window.width(), ExampleLine.HEIGHT), "from edge to edge"
    assert at.bottom() < place(day.window.main, day.window).top()
    for name in NAMES:
        day.go_to(name)
        assert day.window.example.isVisible() and place(day.window.example, day.window) == at, name


def test_where_a_stop_needs_the_room_it_is_not_there_at_all(tmp_path: Path) -> None:
    """Rather than squeezed. And the way on is always there."""

    day = Day(tmp_path, OneMac(dict.fromkeys(("chrome", "edge", "vscode", "cursor"), NOT_THERE)))
    day.programs.look()
    day.go_to("Browser and editor")
    day.programs.connect_to("chrome")
    pump()
    assert not day.window.example.isVisible() and day.buttons()
    day.go_to("What it does")
    assert day.window.example.isVisible()
    for size, is_there in (((640, 480), False), ((690, 640), False), ((820, 540), False), ((820, 620), True)):
        day.window.resize(*size)
        pump()
        assert day.window.example.isVisible() is is_there, size


def test_after_a_stop_without_it_the_next_sign_draws_itself_all_the_same(tmp_path: Path) -> None:
    day = Day(tmp_path, OneMac(dict.fromkeys(("chrome", "edge", "vscode", "cursor"), NOT_THERE)))
    day.programs.look()
    day.go_to("Browser and editor")
    day.programs.connect_to("chrome")
    pump()
    assert not day.window.example.isVisible()
    day.go_to("Another Mac")
    assert day.window.example.isVisible() and day.window.example._comes.moving


def test_the_buttons_keep_their_place_and_the_picture_stays_when_something_has_to_be_said(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Focus and strain")
    before = place(day.window.main, day.window)
    day.store.lose(STOPPED)
    pump()
    assert day.window.away.isVisible() and day.window.example.isVisible()
    assert place(day.window.main, day.window) == before
    assert not place(day.window.away, day.window).intersects(place(day.window.example, day.window))


def test_in_a_larger_window_words_picture_and_buttons_stay_together(tmp_path: Path) -> None:
    day = Day(tmp_path)
    together = [place(part, day.window).top() for part in (day.window.example, day.window.main)]
    day.window.resize(1440, 900)
    pump()
    assert [place(part, day.window).top() for part in (day.window.example, day.window.main)] == together
    assert place(day.window.example, day.window).width() == 1440
