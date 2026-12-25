"""The quiet hours: drawn with the hand, set by the keyboard, read in words."""

from __future__ import annotations

import random
import re
from datetime import UTC

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QAccessible, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.views.settings.hour import HOW
from cortex.apps.desktop_shell.views.settings.quiet_hours import QuietHours
from cortex.apps.desktop_shell.views.settings.week import (
    DAYS,
    HOURS,
    Place,
    Week,
    drawn,
    in_short,
    in_words,
    is_quiet,
    span_at,
    week_of,
)
from cortex.services.presentation.words import Calendar
from cortex.tests.support.desktop import (
    Painted,
    chain,
    counted,
    picture,
    pixels,
    pump,
    shown,
    spoken,
)
from cortex.tests.support.reading import read

BY_24, BY_12 = Calendar(UTC), Calendar(UTC, hours24=False)
WORKING = DAYS[:5]
EVENING = ((18, 24),)
ALL_DAY = ((0, 24),)
NIGHT = ((0, 7), (22, 24))


# -- the week, without a window ---------------------------------------------


def test_drawing_changes_only_what_was_drawn_over() -> None:
    evening = [(0, hour) for hour in range(18, 24)]
    week = drawn({"tuesday": EVENING}, evening, True)
    assert week == {"monday": EVENING, "tuesday": EVENING}
    assert drawn(week, [(1, hour) for hour in range(18, 24)], False) == {"monday": EVENING}
    assert drawn(week, evening, True) == week
    assert drawn({}, [], True) == {}


def test_hours_in_a_row_are_one_span_and_a_wiped_one_parts_them() -> None:
    week = drawn({}, [(0, 9), (0, 11), (0, 10)], True)
    assert week == {"monday": ((9, 12),)}
    assert drawn(week, [(0, 10)], False) == {"monday": ((9, 10), (11, 12))}


def test_the_hours_around_one_are_found() -> None:
    week = {"monday": ((9, 11), (18, 24))}
    assert [span_at(week, (0, hour)) for hour in (8, 9, 10, 11, 23)] == [None, (9, 11), (9, 11), None, (18, 24)]
    assert not is_quiet(week, (1, 9))


@pytest.mark.parametrize(("found", "week"), [
    ({"monday": [[9, 11], [18, 24]]}, {"monday": ((9, 11), (18, 24))}),
    ({"monday": [[18, 24], [10, 12], [9, 11]]}, {"monday": ((9, 12), (18, 24))}),
    ({"monday": [[-3, 2], [22, 40]]}, {"monday": ((0, 2), (22, 24))}),
    ({"monday": [[11, 9], [5, 5], [30, 40]]}, {}),
    ({"monday": ["on", "on", "quiet", "on"], "tuesday": [[9]], "friday": 7, "someday": [[1, 2]]}, {}),
    ({"monday": [[9.5, 11], [None, 3], "ab"]}, {}),
    (None, {}), ([], {}), ("monday", {}),
])
def test_what_makes_no_sense_in_a_week_is_left_out(found: object, week: Week) -> None:
    assert week_of(found) == week


@pytest.mark.parametrize(("week", "words"), [
    ({}, ""),
    (dict.fromkeys(WORKING, ((9, 11),)), "Quiet on weekdays from 9 to 11."),
    ({"monday": EVENING}, "Quiet on Monday from 18 to midnight."),
    (dict.fromkeys(DAYS, ((12, 14),)), "Quiet every day from 12 to 14."),
    (dict.fromkeys(DAYS, ALL_DAY), "Quiet all week."),
    (
        {**dict.fromkeys(WORKING, ((9, 11), (18, 24))), **dict.fromkeys(("saturday", "sunday"), ALL_DAY)},
        "Quiet on weekdays from 9 to 11 and from 18 to midnight, and on Saturday and Sunday all day.",
    ),
    (
        dict.fromkeys(("monday", "tuesday", "wednesday", "saturday"), ((6, 7),)),
        "Quiet on Monday, Tuesday, Wednesday and Saturday from 6 to 7.",
    ),
    (dict.fromkeys(DAYS[1:5], ((6, 7),)), "Quiet Tuesday to Friday from 6 to 7."),
])
def test_the_week_is_said_as_a_person_would(week: Week, words: str) -> None:
    assert in_words(week, BY_24) == words


@pytest.mark.parametrize(("week", "words"), [
    (dict.fromkeys(DAYS, NIGHT), "Quiet every day from 22 to 7."),
    ({"sunday": ((22, 24),), "monday": ((0, 6),)}, "Quiet on Sunday from 22 to 6."),
    # From Friday on this would be longer than what stands in the drawing.
    (dict.fromkeys(WORKING, NIGHT), "Quiet on weekdays from midnight to 7 and from 22 to midnight."),
    ({"tuesday": ((7, 24),), "wednesday": ((0, 14),)},
     "Quiet on Tuesday from 7 to midnight, and on Wednesday from midnight to 14."),
    ({"tuesday": ((7, 24),), "wednesday": ((0, 7),)},
     "Quiet on Tuesday from 7 to midnight, and on Wednesday from midnight to 7."),
    ({"saturday": ((18, 24),), "sunday": ALL_DAY, "monday": ((0, 3),)},
     "Quiet on Monday from midnight to 3, on Saturday from 18 to midnight, and on Sunday all day."),
])
def test_a_night_is_one_thing_if_that_is_shorter(week: Week, words: str) -> None:
    assert in_words(week, BY_24) == words


def test_the_hours_are_written_as_this_mac_writes_them() -> None:
    week = {"friday": ((12, 14), (18, 24)), "sunday": ((9, 12),)}
    assert in_words(week, BY_12) == (
        "Quiet on Friday from noon to 2 pm and from 6 pm to midnight, and on Sunday from 9 am to noon."
    )


@pytest.mark.parametrize("week", [
    {},
    {"monday": EVENING},
    dict.fromkeys(DAYS, NIGHT),
    {**dict.fromkeys(WORKING, ((9, 11), (18, 24))), **dict.fromkeys(("saturday", "sunday"), ALL_DAY)},
])
def test_up_to_two_kinds_of_days_are_said_in_full(week: Week) -> None:
    assert in_short(week, BY_24) == in_words(week, BY_24)


def test_a_week_of_many_kinds_of_days_is_said_in_short() -> None:
    """Which hours they are stands in the drawing. In words it would be a wall."""

    uneven = {name: ((9 + at, 12 + at), (20, 22)) for at, name in enumerate(DAYS)}
    assert len(in_words(uneven, BY_12)) > 250
    assert in_short(uneven, BY_24) == in_short(uneven, BY_12) == "Quiet for 35 hours, on every day."
    three = {name: spans for name, spans in uneven.items() if name in WORKING[:3]}
    assert in_short(three, BY_24) == "Quiet for 15 hours, on three days."
    crumbs = {"friday": ((1, 2), (4, 5), (9, 11))}
    assert in_short(crumbs, BY_24) == "Quiet for 4 hours, on one day."


def test_the_words_say_neither_more_nor_less_than_the_week() -> None:
    """Whoever reads the sentence can draw the same week again."""

    chance = random.Random(5)
    for turn in range(400):
        week: Week = {}
        for _ in range(chance.randrange(1, 6)):
            begin, days = chance.randrange(24), chance.sample(range(7), chance.randrange(1, 8))
            hours = range(begin, chance.randrange(begin, 24) + 1)
            week = drawn(week, [(day, hour) for day in days for hour in hours], turn % 5 > 0)
        assert _read(in_words(week, BY_24)) == {
            (day, hour) for day in range(7) for hour in range(HOURS) if is_quiet(week, (day, hour))
        }


def _read(words: str) -> set[Place]:
    if not words:
        return set()
    said = words.removeprefix("Quiet ").rstrip(".").replace("all week", "every day all day")
    name = "(?:" + "|".join(name.capitalize() for name in DAYS) + ")"
    on = f"every day|on weekdays|{name} to {name}|on {name}(?:(?:, | and ){name})*"
    span = r"from \w+ to \w+"
    group = f"({on}) (all day|{span}(?:(?:, | and ){span})*)"
    assert re.fullmatch(f"{group}(?:(?:, and |, ){group})*", said), said
    return {
        ((day + hour // 24) % 7, hour % 24)
        for on, when in re.findall(group, said) for day in _days(on) for begin, end in _spans(when)
        for hour in range(begin, end if end > begin else end + 24)
    }


def _days(on: str) -> list[int]:
    if on == "every day":
        return list(range(7))
    if on == "on weekdays":
        return list(range(5))
    named = [[name.capitalize() for name in DAYS].index(name) for name in re.findall(r"[A-Z]\w+", on)]
    return list(range(named[0], named[1] + 1)) if " to " in on else named


def _spans(when: str) -> list[tuple[int, int]]:
    if when == "all day":
        return [(0, 24)]
    at = {"midnight": 0}
    spans = re.findall(r"from (\w+) to (\w+)", when)
    return [(int(at.get(begin, begin)), 24 if end == "midnight" else int(end)) for begin, end in spans]


# -- drawn with the hand ----------------------------------------------------


def open_week(week: Week | None = None, calendar: Calendar = BY_24, width: int = 600) -> tuple[QuietHours, list[Week]]:
    hours, heard = QuietHours(week or {}, calendar=lambda: calendar), []
    hours.changed.connect(heard.append)
    shown(hours, QWidget(), width=width)
    return hours, heard


def middle(hours: QuietHours, place: Place) -> QPoint:
    return hours.box(place).center()


def drag(hours: QuietHours, *places: Place) -> None:
    QTest.mousePress(hours, Qt.MouseButton.LeftButton, pos=middle(hours, places[0]))
    for place in places[1:]:
        QTest.mouseMove(hours, middle(hours, place))
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, places[-1]))


@pytest.mark.parametrize("width", [320, 600, 977])
def test_every_hour_can_be_met(width: int) -> None:
    hours, heard = open_week(width=width)
    for place in [(0, 0), (6, 23), (3, 11), (1, 17)]:
        drag(hours, place)
        assert heard.pop() == {DAYS[place[0]]: ((place[1], place[1] + 1),)}
        drag(hours, place)
        assert heard.pop() == {}


def test_one_stroke_down_the_page_is_that_hour_of_every_day() -> None:
    hours, heard = open_week()
    drag(hours, (0, 20), (6, 20))
    assert heard == [dict.fromkeys(DAYS, ((20, 21),))], "the hand was faster than the events"


def test_one_stroke_along_a_line_is_a_whole_day() -> None:
    hours, heard = open_week()
    drag(hours, (5, 0), (5, 23))
    assert heard == [{"saturday": ALL_DAY}]


def test_a_stroke_that_begins_on_a_stroke_wipes_and_draws_nothing() -> None:
    hours, heard = open_week(dict.fromkeys(DAYS, ((9, 12),)))
    drag(hours, (0, 10), (3, 10), (3, 4))
    assert heard == [{
        **dict.fromkeys(DAYS[:3], ((9, 10), (11, 12))), "thursday": ((11, 12),),
        **dict.fromkeys(DAYS[4:], ((9, 12),)),
    }]


def test_the_stroke_grows_under_the_hand_and_counts_when_the_hand_is_lifted() -> None:
    hours, heard = open_week()
    QTest.mousePress(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (0, 9)))
    QTest.mouseMove(hours, middle(hours, (0, 11)))
    assert hours.week == {"monday": ((9, 12),)} and not heard
    assert "9 to 12" in written(hours), "whoever draws sees how far they have come"
    hours.show_week({})  # Cortex says how it was before.
    assert hours.week == {"monday": ((9, 12),)}
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (0, 11)))
    assert len(heard) == 1
    hours.show_week({})
    assert hours.week == {}


def begin(hours: QuietHours, *places: Place) -> None:
    """A stroke that is not finished."""

    QTest.mousePress(hours, Qt.MouseButton.LeftButton, pos=middle(hours, places[0]))
    for place in places[1:]:
        QTest.mouseMove(hours, middle(hours, place))


def pass_over(hours: QuietHours, place: Place) -> None:
    """The pointer goes there, and no button is down."""

    at = QPointF(middle(hours, place))
    none, key = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
    QApplication.sendEvent(hours, QMouseEvent(QEvent.Type.MouseMove, at, hours.mapToGlobal(at), none, none, key))


def test_escape_takes_an_unfinished_stroke_back_and_leaves_the_window_open() -> None:
    before = {"monday": ((9, 11),)}
    hours, heard = open_week(before)
    begin(hours, (2, 9), (4, 12))
    assert hours.week != before
    QTest.keyClick(hours.window().focusWidget(), Qt.Key.Key_Escape)
    assert hours.week == before and hours.window().isVisible()
    QTest.mouseMove(hours, middle(hours, (5, 5)))
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (5, 5)))
    assert hours.week == before and heard == [], "the hand that is still down draws nothing more"
    QTest.keyClick(hours.window().focusWidget(), Qt.Key.Key_Escape)
    assert hours.window().isVisible() and hours.week == before, "one more changes nothing"


def test_a_hand_that_was_lifted_where_nobody_could_tell_has_finished() -> None:
    """macOS keeps a release for itself now and then."""

    hours, heard = open_week()
    begin(hours, (0, 9), (0, 11))
    pass_over(hours, (3, 20))
    assert heard == [{"monday": ((9, 12),)}] == [hours.week]
    pass_over(hours, (5, 2))
    assert len(heard) == 1
    hours.show_week({"sunday": ((1, 2),)})
    assert hours.week == {"sunday": ((1, 2),)}, "and the drawing goes with what holds"


def test_a_stroke_nobody_can_finish_any_more_does_not_count() -> None:
    hours, heard = open_week()
    begin(hours, (0, 9), (0, 11))
    hours.hide()
    assert hours.week == {} and heard == []
    hours.show()
    pump()
    pass_over(hours, (3, 20))
    assert hours.week == {}


def test_another_button_neither_draws_nor_ends_a_stroke() -> None:
    hours, heard = open_week()
    begin(hours, (0, 9), (0, 11))
    QTest.mouseRelease(hours, Qt.MouseButton.RightButton, pos=middle(hours, (0, 11)))
    assert heard == []
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (0, 11)))
    assert heard == [{"monday": ((9, 12),)}]


def test_while_the_hand_draws_the_keyboard_waits() -> None:
    hours, heard = open_week()
    begin(hours, (0, 9), (0, 11))
    at = hours.window().focusWidget()
    press(hours, RIGHT, DOWN)
    hours.turn()
    QTest.keyRelease(at, Qt.Key.Key_Shift)
    assert hours.window().focusWidget() is at and heard == [] and hours.week == {"monday": ((9, 12),)}
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (0, 11)))
    assert heard == [{"monday": ((9, 12),)}]


def test_beside_the_lines_nothing_is_drawn() -> None:
    hours, heard = open_week()
    for point in (QPoint(4, 40), QPoint(300, 6)):
        QTest.mouseClick(hours, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseClick(hours, Qt.MouseButton.RightButton, pos=middle(hours, (1, 1)))
    assert not heard and hours.week == {}


def test_a_hand_that_goes_on_past_the_edge_has_drawn_up_to_it() -> None:
    hours, heard = open_week()
    QTest.mousePress(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (4, 21)))
    QTest.mouseMove(hours, QPoint(hours.width() + 60, middle(hours, (4, 21)).y()))
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=QPoint(hours.width() + 60, 10))
    assert heard == [{"friday": ((21, 24),)}]


def test_what_is_drawn_stands_in_the_picture() -> None:
    """In the colour of the lines, for it has not happened yet, and thicker than they are."""

    hours, _ = open_week({"tuesday": ((9, 11),), "sunday": EVENING})
    grey = pixels(picture(hours), DAY.lane)

    def stroke(day: int) -> tuple[int, int]:
        beside = hours.box((day, 0)).center().y() + 2
        across = [point.x() for point in grey if point.y() == beside and point.x() >= hours.box((day, 0)).left()]
        return (min(across), max(across)) if across else (0, 0)

    left, right = stroke(1)
    assert abs(left - hours.box((1, 9)).left()) <= 1 and abs(right - hours.box((1, 10)).right()) <= 1
    assert stroke(6)[1] == hours.width() - 1, "midnight is the end of the line"
    assert stroke(0) == (0, 0)


def written(hours: QuietHours) -> list[str]:
    """What stands above the lines, from left to right."""

    pump()
    words = [seen for seen in read(hours) if seen.box.bottom() < 24]
    return [seen.words for seen in sorted(words, key=lambda seen: seen.box.left())]


def test_the_pointer_shows_what_a_press_would_draw_and_at_what_time() -> None:
    hours, _ = open_week({"monday": ((9, 11),)})
    before = picture(hours)
    assert written(hours) == ["0", "6", "12", "18", "24"]
    QTest.mouseMove(hours, middle(hours, (4, 14)))
    assert written(hours) == ["0", "6", "12", "14 to 15", "18", "24"]
    assert picture(hours) != before
    QTest.mouseMove(hours, middle(hours, (0, 10)))
    assert written(hours) == ["0", "6", "9 to 11", "12", "18", "24"], "of a stroke, from when to when"
    QTest.mouseMove(hours, middle(hours, (0, 12)))
    assert written(hours) == ["0", "6", "12 to 13", "18", "24"], "nothing is written over anything"
    QApplication.sendEvent(hours, QEvent(QEvent.Type.Leave))
    assert picture(hours) == before


def test_the_hours_above_are_written_as_this_mac_writes_them() -> None:
    hours, _ = open_week(calendar=BY_12)
    assert written(hours) == ["midnight", "6 am", "noon", "6 pm", "midnight"]
    narrow, _ = open_week(calendar=BY_12, width=399)
    assert written(narrow) == ["midnight", "noon", "midnight"], "in the smallest window"
    QTest.mouseMove(hours, middle(hours, (0, 9)))
    assert "9 am to 10 am" in written(hours)


# -- by the keyboard, and for those who listen ------------------------------


def press(hours: QuietHours, *keys: Qt.Key, shift: bool = False) -> None:
    """``shift`` is held all the while, and somebody has to let go of it."""

    for key in keys:
        at = hours.window().focusWidget()
        if shift:
            QApplication.sendEvent(at, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ShiftModifier))
        else:
            QTest.keyClick(at, key)


LEFT, RIGHT, UP, DOWN = Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down


def test_tab_stops_once_and_arrows_go_on_from_there() -> None:
    hours, heard = open_week()
    window = hours.window()
    assert chain(window) == [hours.here]
    QTest.keyClick(window, Qt.Key.Key_Tab)
    assert hours.here.place == (0, 9), "where the working day begins"
    press(hours, DOWN, DOWN, RIGHT, RIGHT, LEFT, UP)
    assert window.focusWidget() is hours.here and hours.here.place == (1, 10)
    assert ring_of(hours).around is hours.here
    press(hours, Qt.Key.Key_Space)
    assert heard == [{"tuesday": ((10, 11),)}]
    press(hours, Qt.Key.Key_Space)
    assert heard[1:] == [{}]
    assert chain(window) == [hours.here] and hours.here.place == (1, 10), "Tab comes back to where somebody was"


def test_shift_with_the_arrows_goes_on_drawing_and_is_one_change() -> None:
    hours, heard = open_week()
    hours.go((0, 9))
    press(hours, Qt.Key.Key_Space)
    heard.clear()
    press(hours, RIGHT, RIGHT, DOWN, shift=True)
    assert hours.week == {"monday": ((9, 12),), "tuesday": ((11, 12),)} and not heard
    hours.show_week({})
    assert hours.week, "whoever draws goes on"
    QTest.keyRelease(hours.window().focusWidget(), Qt.Key.Key_Shift)
    assert heard == [{"monday": ((9, 12),), "tuesday": ((11, 12),)}]
    press(hours, UP, Qt.Key.Key_Space)
    heard.clear()
    press(hours, LEFT, shift=True)
    assert hours.week["monday"] == ((9, 10),), "and it goes on wiping"


def test_space_in_the_middle_of_it_says_it_all_at_once() -> None:
    hours, heard = open_week({"monday": ((9, 10),)})
    hours.go((0, 9))
    press(hours, RIGHT, RIGHT, shift=True)
    press(hours, Qt.Key.Key_Space)
    QTest.keyRelease(hours.window().focusWidget(), Qt.Key.Key_Shift)
    assert heard == [{"monday": ((9, 11),)}]


def test_escape_takes_back_what_shift_has_drawn_too() -> None:
    hours, heard = open_week({"monday": ((9, 10),)})
    hours.go((0, 9))
    press(hours, RIGHT, RIGHT, shift=True)
    assert hours.week == {"monday": ((9, 12),)}
    press(hours, Qt.Key.Key_Escape)
    assert hours.week == {"monday": ((9, 10),)} and hours.window().isVisible()
    QTest.keyRelease(hours.window().focusWidget(), Qt.Key.Key_Shift)
    press(hours, DOWN)
    assert heard == []


def test_what_the_keyboard_has_drawn_counts_when_it_goes_elsewhere() -> None:
    hours, heard = open_week({"monday": ((9, 10),)})
    hours.go((0, 9))
    press(hours, RIGHT, shift=True)
    press(hours, DOWN)
    assert heard == [{"monday": ((9, 11),)}]
    press(hours, RIGHT, shift=True)
    assert len(heard) == 1, "there was nothing to wipe"
    hours.go((0, 10))
    press(hours, RIGHT, shift=True)
    hours.window().setFocus()
    pump()
    assert heard[1:] == [{"monday": ((9, 12),)}]
    hours.go((0, 11))
    press(hours, RIGHT, shift=True)
    QTest.mousePress(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (4, 4)))
    assert heard[2:] == [{"monday": ((9, 13),)}], "also when the hand takes over"
    QTest.mouseRelease(hours, Qt.MouseButton.LeftButton, pos=middle(hours, (4, 4)))


def test_at_the_edge_the_arrows_stay() -> None:
    hours, _ = open_week()
    for corner, keys in (((0, 0), (UP, LEFT)), ((6, 23), (DOWN, RIGHT))):
        hours.go(corner)
        press(hours, *keys)
        assert hours.here.place == corner and hours.window().focusWidget() is hours.here


def test_the_hour_where_the_keyboard_is_says_its_time_and_whether_it_is_quiet() -> None:
    hours, _ = open_week({"monday": EVENING})
    hours.go((0, 18))
    assert spoken(hours.here) == "Monday, 18 to 19, quiet" and hours.here.isChecked()
    press(hours, LEFT)
    assert spoken(hours.here) == "Monday, 17 to 18" and not hours.here.isChecked()
    press(hours, Qt.Key.Key_Space)
    assert spoken(hours.here) == "Monday, 17 to 18, quiet" and hours.here.isChecked()
    hours.go((6, 23))
    assert spoken(hours.here) == "Sunday, 23 to midnight"


def test_how_it_is_done_is_told_to_those_who_listen_and_to_the_view() -> None:
    hours, _ = open_week()
    told: list[bool] = []
    hours.by_keyboard.connect(told.append)
    for place in ((0, 9), (2, 14)):
        hours.go(place)
        found = QAccessible.queryAccessibleInterface(hours.here)
        assert found.text(QAccessible.Text.Help) == HOW
    for word in ("Arrows", "Space", "Shift"):
        assert word in HOW
    assert told == [True], "from one hour to the next it stays"
    hours.window().setFocus()
    assert told == [True, False]
    drag(hours, (1, 1))
    assert told == [True, False], "the hand needs no help"


@pytest.mark.parametrize("key", [Qt.Key.Key_Space, Qt.Key.Key_Return])
def test_after_a_stroke_by_hand_space_does_nothing_to_the_week(key: Qt.Key) -> None:
    """There is no ring, so nobody knows that the keyboard is in the drawing."""

    hours, heard = open_week()
    drag(hours, (0, 9), (0, 16))
    press(hours, key)
    assert hours.week == {"monday": ((9, 17),)} and len(heard) == 1
    press(hours, RIGHT, key)
    assert hours.week == {"monday": ((9, 10), (11, 17))}, "after an arrow there is one"


@pytest.mark.parametrize("above", [0, 300, 900])
def test_the_week_comes_into_view_with_the_keyboard(above: int) -> None:
    """All of it, so that the hours stand above the lines wherever the arrows go."""

    page, first, hours, last = Page(), QWidget(), QuietHours({}, calendar=lambda: BY_24), QWidget()
    first.setFixedHeight(above)
    last.setFixedHeight(900)
    for part in (first, hours, last):
        page.column.put(part)
    window = shown(page, width=600, height=360)

    def in_sight(part: QWidget) -> bool:
        there = QRect(part.mapTo(page.viewport(), QPoint(0, 0)), part.size())
        return page.viewport().rect().contains(there)

    QTest.keyClick(window, Qt.Key.Key_Tab)
    pump()
    assert window.focusWidget() is hours.here and in_sight(hours)
    page.verticalScrollBar().setValue(0 if above else 900)
    for _ in range(6):
        press(hours, DOWN)
        pump()
        assert in_sight(hours.here) and in_sight(hours)


def test_every_step_is_another_one_to_those_who_listen() -> None:
    """VoiceOver reads out what gets the keyboard, and nothing if the same has it still."""

    hours, _ = open_week()
    hours.go((0, 9))
    before = hours.here
    press(hours, RIGHT)
    assert hours.here is not before and not before.isVisible()


def test_the_time_stands_above_only_while_the_ring_is_there() -> None:
    hours, _ = open_week()
    hours.go((2, 14))
    assert "14 to 15" in written(hours)
    hours.window().setFocus()
    assert "14 to 15" not in written(hours) and ring_of(hours).around is None
    drag(hours, (2, 14))
    QApplication.sendEvent(hours, QEvent(QEvent.Type.Leave))
    assert "14 to 15" not in written(hours), "the hand has no ring"


def test_a_hand_that_takes_over_from_the_keyboard_needs_no_ring() -> None:
    hours, _ = open_week()
    hours.go((2, 14))
    drag(hours, (2, 14))
    assert ring_of(hours).around is None and hours.window().focusWidget() is hours.here
    QApplication.sendEvent(hours, QEvent(QEvent.Type.Leave))
    assert "14 to 15" not in written(hours)
    drag(hours, (5, 3))
    assert hours.here.place == (5, 3) and ring_of(hours).around is None


def test_the_hours_above_are_drawn_again_when_the_keyboard_comes_and_goes() -> None:
    hours, _ = open_week()
    head = QPoint(hours.width() // 2, 5)
    painted = Painted(hours)
    for step in (lambda: hours.go((2, 14)), hours.window().setFocus, lambda: hours.go((2, 15))):
        painted.boxes.clear()
        step()
        pump()
        assert any(box.contains(head) for box in painted.boxes)


def test_a_pointer_that_lies_there_does_not_speak_for_the_keyboard() -> None:
    hours, _ = open_week()
    QTest.mouseMove(hours, middle(hours, (5, 3)))
    assert "3 to 4" in written(hours)
    hours.go((2, 14))
    assert "14 to 15" in written(hours) and "3 to 4" not in written(hours)
    QTest.mouseMove(hours, middle(hours, (5, 2)))
    assert "2 to 3" in written(hours)
    press(hours, Qt.Key.Key_Space)
    assert "14 to 15" in written(hours)


def test_the_ring_goes_along_when_the_window_grows() -> None:
    hours, _ = open_week()
    hours.go((0, 23))
    hours.window().resize(900, 400)
    pump()
    assert abs(hours.here.geometry().center().x() - middle(hours, (0, 23)).x()) <= 1


def test_the_same_week_again_paints_nothing() -> None:
    hours, _ = open_week({"monday": EVENING})
    pump()
    with counted() as count:
        hours.show_week({"monday": EVENING})
        pump()
    assert count.paints == 0
