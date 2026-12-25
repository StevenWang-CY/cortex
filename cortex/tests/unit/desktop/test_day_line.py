"""The line of a day on which somebody can press, by hand, by the keyboard, and by ear."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QAccessible, QHelpEvent, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, theme
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.timetable import LOOKS
from cortex.libs.schemas.views import DayView, Part, Timetable, Word
from cortex.scripts.desktop_scenes import documents
from cortex.tests.support.desktop import (
    Painted,
    assert_at_rest,
    assert_the_ring_crosses_no_words,
    chain,
    picture,
    pixels,
    pump,
    role,
    shown,
    spoken,
    until,
)

MINUTE = 60_000
ERROR, MORNING, AFTERNOON = (
    "8:41 to 9:08 was hard going: the same error.", "9:14 to 10:08, with one thing.", "14:20 to 15:27, with one thing.",
)


def table(name: str = "two Macs") -> Timetable:
    return DayView.model_validate(documents("day")[name]).table


def line_of(day: Timetable | None = None, *beside: QWidget, size: str = "window") -> DayLine:
    made = DayLine(day or table(), size, margin=24)  # type: ignore[arg-type]
    shown(made, *beside, width=400 if size == "window" else 1200)
    return made


def pressed(line: DayLine) -> list[tuple[str, int]]:
    heard: list[tuple[str, int]] = []
    line.pressed.connect(lambda part, moment: heard.append((part.said, moment)))
    line.passed.connect(lambda: heard.append(("beside", 0)))
    return heard


def at(line: DayLine, moment: int, down: int = 0) -> QPoint:
    """Where this moment is on the line at this Mac, or so far below that."""

    day, (first, last), here = line._table, line.drawing().hours, line.drawing().lanes[0]
    return QPoint(
        round(first + (moment - day.start) / (day.end - day.start) * (last - first)), round(here) + down
    )


def click(line: DayLine, point: QPoint) -> None:
    QTest.mouseClick(line, Qt.MouseButton.LeftButton, pos=point)


def middle(part: Part) -> int:
    return (part.start + part.end) // 2


# -- by hand ----------------------------------------------------------------


@pytest.mark.parametrize("size", ["window", "page"])
def test_a_press_finds_what_is_meant_at_that_moment(size: str) -> None:
    """What was hard going goes first, then a piece, and else there are the hours."""

    line = line_of(size=size)
    heard = pressed(line)
    parts = {part.said: part for part in line.parts}
    for said in (ERROR, MORNING, AFTERNOON, "10:28 to 10:55."):
        click(line, at(line, middle(parts[said])))
        assert heard[-1][0] == said
        assert abs(heard[-1][1] - middle(parts[said])) < 3 * MINUTE
    before_the_error = parts["8:32 to 10:15."].start + 2 * MINUTE
    click(line, at(line, before_the_error))
    said, moment = heard[-1]
    assert said == "8:32 to 10:15." and line.meant_at(moment) == parts[said], "and not what lies in it"


def test_a_hand_need_not_hit_the_line_itself() -> None:
    line = line_of()
    heard = pressed(line)
    piece = next(part for part in line.parts if part.said == AFTERNOON)
    for down in (-15, 15):
        click(line, at(line, middle(piece), down))
    assert [said for said, _ in heard] == [AFTERNOON, AFTERNOON]


def test_two_minutes_can_be_pressed_as_well() -> None:
    day = table()
    short = day.parts[0].model_copy(update={
        "start": day.start + 60 * MINUTE, "end": day.start + 62 * MINUTE, "said": "9:00 to 9:02.",
    })
    stroke = day.strokes[0].model_copy(update={"start": short.start, "end": short.end, "weight": ()})
    line = line_of(day.model_copy(update={"parts": (short,), "strokes": (stroke,), "underlined": ()}))
    heard = pressed(line)
    click(line, at(line, short.start) - QPoint(3, 0))
    [(said, moment)] = heard
    assert said == short.said and short.start <= moment <= short.end


def test_beside_every_stretch_nothing_is_meant() -> None:
    line = line_of()
    heard = pressed(line)
    lunch, studio = table().start + 5 * 60 * MINUTE, line.drawing().lanes[1]
    click(line, at(line, lunch))
    click(line, QPoint(at(line, middle(line.parts[1])).x(), round(studio) + 20))
    assert heard == [("beside", 0), ("beside", 0)]


def test_whoever_lets_go_elsewhere_has_thought_better_of_it() -> None:
    line = line_of()
    heard = pressed(line)
    one, other = at(line, middle(line.parts[1])), at(line, middle(line.parts[2]))
    QTest.mousePress(line, Qt.MouseButton.LeftButton, pos=one)
    QTest.mouseRelease(line, Qt.MouseButton.LeftButton, pos=other)
    QTest.mousePress(line, Qt.MouseButton.LeftButton, pos=one)
    QTest.mouseRelease(line, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    QTest.mouseClick(line, Qt.MouseButton.RightButton, pos=one)
    assert heard == []


def rest_on(line: DayLine, point: QPoint) -> str:
    """The pointer stands still there for a moment. What it is told."""

    QToolTip.hideText()
    until(lambda: not QToolTip.isVisible())
    QApplication.sendEvent(line, QHelpEvent(QEvent.Type.ToolTip, point, line.mapToGlobal(point)))
    page = QTextDocument()
    page.setHtml(QToolTip.text() if QToolTip.isVisible() else "")
    return page.toPlainText()


def test_a_pointer_that_rests_reads_what_the_line_says_there_and_nothing_is_drawn() -> None:
    line = line_of()
    window = line.window()
    assert_at_rest(window)
    painted = [Painted(line), Painted(window)]
    there = at(line, middle(line.parts[2]))
    QTest.mouseMove(line, there)
    assert rest_on(line, there) == AFTERNOON
    assert rest_on(line, QPoint(2, 2)) == ""
    pump()
    assert [one.boxes for one in painted] == [[], []]
    QToolTip.hideText()


def test_a_ring_says_when_cortex_spoke_and_goes_before_the_line_under_it() -> None:
    line = line_of()
    [first, second] = line._rings(line.drawing())
    assert rest_on(line, first.toPoint()) == "Cortex spoke at 8:49."
    assert rest_on(line, second.toPoint() + QPoint(6, 0)) == "Cortex spoke at 11:58.", "it is on the other Mac"
    assert rest_on(line, first.toPoint() + QPoint(0, 13)) == ERROR
    line.set_table(table("paused"), held=True)
    assert rest_on(line, line._rings(line.drawing())[0].toPoint()) == "Cortex spoke at 8:49."
    QToolTip.hideText()


# -- by the keyboard ----------------------------------------------------------


def test_the_line_is_one_stop_and_the_arrows_go_through_the_day() -> None:
    before, after = Button("Before"), Button("After")
    line = DayLine(table(), "window", margin=24)
    window = shown(before, line, after)
    assert [spoken(stop) for stop in chain(window)] == ["Before", ERROR, "After"]
    line.stretches[1].setFocus(Qt.FocusReason.TabFocusReason)
    read = []
    for key in (Qt.Key.Key_Left, *[Qt.Key.Key_Right] * 4, Qt.Key.Key_Left):
        QTest.keyClick(window.focusWidget(), key)
        read.append(spoken(window.focusWidget()))
    assert read == [ERROR, MORNING, AFTERNOON, AFTERNOON, AFTERNOON, MORNING], "of the mere hours there is nothing to tell"
    assert ring_of(line).around is window.focusWidget()
    assert [spoken(stop) for stop in chain(window)] == ["Before", MORNING, "After"], "it comes back to where it was"


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_return_presses_the_stretch_at_a_moment_that_is_its_own(key: Qt.Key) -> None:
    line = line_of()
    heard = pressed(line)
    for stretch in line.stretches:
        stretch.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(stretch, key)
        said, moment = heard[-1]
        assert said == stretch.part.said
        meant = line.meant_at(moment)
        assert meant is not None and meant.said == said, "nothing else is meant there"


def test_the_ring_around_a_stretch_touches_no_words_wherever_it_goes() -> None:
    for name in ("two Macs", "hard going", "day ended"):
        for size in ("window", "page"):
            line = line_of(table(name), size=size)
            for stretch in [one for one in line.stretches if one.part.told]:
                line.stop_near(stretch.part.start)
                assert_the_ring_crosses_no_words(line.window())


def test_a_minute_later_the_keyboard_is_where_it_was() -> None:
    line = line_of()
    window, day = line.window(), table()
    here = line.stop_near(day.end)
    assert here is not None and spoken(here) == AFTERNOON
    here.setFocus(Qt.FocusReason.TabFocusReason)
    later = [
        part.model_copy(update={"end": part.end + MINUTE, "said": part.said.replace("15:27", "15:28")})
        if part.said.endswith("15:27.") or part.said == AFTERNOON else part
        for part in day.parts
    ]
    line.set_table(day.model_copy(update={"parts": tuple(later)}))
    pump()
    assert window.focusWidget() is here and ring_of(line).around is here
    assert spoken(here) == AFTERNOON.replace("15:27", "15:28")
    assert here.geometry().right() == pytest.approx(at(line, later[2].end).x(), abs=2), "and the ring goes on with it"


def test_without_a_stretch_the_line_is_a_picture_and_no_stop() -> None:
    before = Button("Before")
    line = DayLine(table("screen shared"), "window", margin=24)
    window = shown(before, line)
    assert line.stretches == [] and [spoken(stop) for stop in chain(window)] == ["Before"]
    line.set_table(table())
    assert len(line.stretches) == 6
    line.set_table(table("screen shared"))
    pump()
    assert line.stretches == [] and not line.findChildren(Button)


def test_a_stretch_to_which_nobody_can_say_anything_is_only_read() -> None:
    """So it is while focus and strain are not estimated."""

    day = table()
    line = line_of(day.model_copy(update={"parts": tuple(
        part.model_copy(update={"words": ()}) for part in day.parts
    )}))
    heard = pressed(line)
    there = at(line, middle(day.parts[2]))
    click(line, there)
    assert heard == [("beside", 0)] and line.parts == () and line.stretches == []
    assert rest_on(line, there) == AFTERNOON
    QToolTip.hideText()


# -- by ear -------------------------------------------------------------------


def test_each_stretch_is_a_button_with_its_sentence() -> None:
    line = line_of()
    told = QAccessible.queryAccessibleInterface(line)
    heard = [told.child(index) for index in range(told.childCount())]
    assert [one.text(QAccessible.Text.Name) for one in heard] == [
        "8:32 to 10:15.", ERROR, MORNING, "10:28 to 10:55.", "13:58 to 15:27.", AFTERNOON,
    ], "in the order of time"
    assert {one.role() for one in heard} == {QAccessible.Role.Button}
    assert role(line) is QAccessible.Role.Graphic and spoken(line).startswith("Five hours forty at two Macs")


# -- the highlighter ------------------------------------------------------------


def yellow(line: DayLine) -> tuple[int, int, int, int]:
    """The box around all that is highlighted: left, right, top and bottom."""

    found = pixels(picture(line), DAY.mark)
    xs, ys = [point.x() for point in found], [point.y() for point in found]
    return min(xs), max(xs), min(ys), max(ys)


@pytest.mark.parametrize("size", ["window", "page"])
def test_the_highlighter_goes_from_now_to_the_stretch_that_is_meant(size: str) -> None:
    line = line_of(size=size)
    now, whole = line.drawing().now, yellow(line)
    assert now is not None and whole[0] <= now <= whole[1]
    for part in line.parts:
        line.mean(part)
        [(_, begin, end, y)] = line.places([part])
        left, right, top, bottom = yellow(line)
        assert abs(left - begin) <= 1 and abs(right + 1 - end) <= 1, "from its beginning to its end, and none at now"
        assert top >= y - 12 and bottom <= y + 12 and top < y - LOOKS[size].under < y + LOOKS[size].under < bottom  # type: ignore[index]
    line.mean(None)
    assert yellow(line) == whole


def test_by_night_the_line_can_be_seen_on_the_highlighter() -> None:
    theme().show("night")
    line = line_of()
    piece = line.parts[1]
    line.mean(piece)
    image = picture(line)
    spot = at(line, middle(piece))
    assert image.pixelColor(spot) == NIGHT.on_mark != NIGHT.ink
    assert image.pixelColor(at(line, middle(line.parts[2]))) == NIGHT.ink, "the rest is as it was"


def test_a_stretch_on_another_mac_is_not_here() -> None:
    """The line at the other Mac keeps to itself, wherever this one stands among them."""

    day = table()
    lanes = tuple(lane.model_copy(update={"here": not lane.here}) for lane in day.lanes)
    line = line_of(day.model_copy(update={"lanes": lanes}))
    assert line.places(line.parts) == [], "nobody was here then"
    assert line_of(day.model_copy(update={"parts": (
        Part(start=day.start, end=day.start + MINUTE, said="", words=(Word(word="hard", label=""),)),
    )})).stretches == []
