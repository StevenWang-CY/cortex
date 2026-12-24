"""The day as lines, drawn where the contract says, and drawn once."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect
from PySide6.QtGui import QAccessible, QHelpEvent, QImage, QTextDocument
from PySide6.QtWidgets import QApplication, QToolTip

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.theme.palette import DAY, theme
from cortex.apps.desktop_shell.ui.timetable import LOOKS, Hours, Timetable, height_of
from cortex.libs.schemas.views import DayView, Stroke, Tick
from cortex.libs.schemas.views import Timetable as Table
from cortex.tests.support.desktop import (
    counted,
    picture,
    pixels,
    plain,
    pump,
    role,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import Read, read

CONTRACTS = Path(__file__).resolve().parents[4] / "contracts"
DAYS = {
    name: DayView.model_validate(document)
    for name, document in json.loads((CONTRACTS / "views.json").read_text(encoding="utf-8"))["day"].items()
}
DRAWINGS = json.loads((CONTRACTS / "timetable.json").read_text(encoding="utf-8"))


def wide(table: Table, size: str, width: int, margin: int = 0, **more: Any) -> Timetable:
    made = Timetable(table, size, margin=margin, **more)  # type: ignore[arg-type]
    window = shown()
    window.resize(width, 400)
    made.setParent(window)
    made.setGeometry(0, 0, width, height_of(size, len(table.lanes)))  # type: ignore[arg-type]
    made.show()
    pump()
    return made


@pytest.mark.parametrize("case", [case for case in DRAWINGS if case["frame"]["name"] in LOOKS],
                         ids=lambda case: f"{case['day']}, {case['frame']['name']}")
def test_the_points_are_those_of_the_browser(case: dict[str, Any]) -> None:
    frame, wanted = case["frame"], case["drawing"]
    drawn = wide(DAYS[case["day"]].table, frame["name"], frame["width"], frame["left"]).drawing()
    assert drawn.lanes == wanted["lanes"] and drawn.now == wanted["now"]
    assert [[list(point) for point in line] for line in drawn.lines] == wanted["lines"]
    assert [[list(point) for point in body] for body in drawn.bodies] == wanted["bodies"]
    assert [list(part) for part in drawn.underlined] == wanted["underlined"]
    assert [list(tick) for tick in drawn.ticks] == wanted["ticks"]


def columns(image: QImage, colour: object, y: int) -> list[int]:
    return [x for x in range(image.width()) if image.pixelColor(x, y) == colour]


def test_the_stroke_the_lanes_and_the_marker_are_where_the_points_are() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    image, points = picture(day), day.drawing()
    upper = int(points.lanes[0])
    first, last = points.lines[0][0][0], points.lines[-1][-1][0]
    inked = columns(image, DAY.ink, upper)
    assert abs(min(inked) - first) <= 1.5 and abs(max(inked) - last) <= 1.5
    assert image.pixelColor(397, upper) == DAY.lane, "a Mac's line runs out of the page"
    marker = columns(image, DAY.mark, 30)
    assert points.now is not None and abs(sum(marker) / len(marker) + 0.5 - points.now) <= 1
    assert columns(image, DAY.rule, 30), "the hours"


@pytest.mark.parametrize("size", ["window", "page"])
def test_the_hours_are_written_over_their_lines(size: str) -> None:
    width, margin = (400, 24) if size == "window" else (1200, 56)
    day = wide(DAYS["two Macs"].table, size, width, margin)
    ticks = {label: x for x, label in day.drawing().ticks}
    seen = {one.words: one.box for one in read(day.window()) if one.box.bottom() < 24}
    assert set(seen) == set(ticks)
    image = picture(day)
    for label, box in seen.items():
        assert abs(box.center().x() + 0.5 - ticks[label]) <= 1.5, label
        assert image.pixelColor(int(ticks[label]), 26) in (DAY.rule, DAY.mark)


@pytest.mark.parametrize("size", ["window", "page"])
def test_a_ring_stands_where_cortex_spoke(size: str) -> None:
    """Above the line and not on it, with the ground of the page in it."""

    width, margin = (400, 24) if size == "window" else (1200, 56)
    look = LOOKS[size]  # type: ignore[index]
    day = wide(DAYS["two Macs"].table, size, width, margin)
    image, marks = picture(day), day.drawing().marks
    assert len(marks) == 2
    for x, y in marks:
        middle = y - look.gap * 0.27
        assert image.pixelColor(int(x), int(middle)) == DAY.paper
        beside = [image.pixelColor(int(x) + step, int(middle)).lightness() for step in range(int(look.ring) + 3)]
        assert min(beside) < 130 and beside[-1] > 200, "a ring, and only as large as it says"
        assert middle + look.ring < y - look.stroke / 2


def test_the_numbers_are_those_of_the_browser() -> None:
    """Both draw the same picture. Each has these numbers in its own language."""

    web = CONTRACTS.parent / "cortex/apps/shared/src/ui/timetable.tsx"
    table = re.search(r"const SIZES = \{(.*?)\} as const;", web.read_text(encoding="utf-8"), re.DOTALL)
    assert table is not None
    theirs = {
        name: {key: json.loads(value) for key, value in re.findall(r"(\w+): ([\w.]+)", numbers)}
        for name, numbers in re.findall(r"(\w+): \{(.*?)\}", table[1], re.DOTALL)
    }
    assert {name: asdict(look) for name, look in LOOKS.items()} == {name: theirs[name] for name in LOOKS}


def bars(day: Timetable) -> list[tuple[int, int]]:
    """From where to where each bar of a pause is, below the hours and above the first line."""

    dark = [x for x in range(day.width()) if picture(day).pixelColor(x, 27).lightness() < 130]
    begins = [x for x in dark if x - 1 not in dark]
    return [(begin, next(x for x in range(begin, day.width() + 1) if x not in dark)) for begin in begins]


def over_the_lines(day: Timetable) -> dict[str, QRect]:
    """The hours at the head, and the time at which a pause is over."""

    return {one.words: one.box for one in read(day.window()) if one.box.bottom() < 24}


@pytest.mark.parametrize("name", ["paused, and nobody knows for how long", "day ended"])
@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 1200, 56)])
def test_paused_the_marker_parts_into_two_bars(name: str, size: str, width: int, margin: int) -> None:
    """As on a pause key. The day's line ends at the first."""

    table, look = DAYS[name].table, LOOKS[size]  # type: ignore[index]
    day = wide(table, size, width, margin, held=True)
    assert not pixels(picture(day), DAY.mark)
    (_, first), (second, end) = bars(day)
    assert abs(first - (day.drawing().now or 0)) <= 1
    assert abs(second - first - 0.42 * look.band) <= 1 and abs(end - second - 0.42 * look.band) <= 1
    assert day.set_table(table) and pixels(picture(day), DAY.mark), "resumed"


@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 1200, 56)])
def test_the_second_bar_stands_where_a_pause_is_over_and_says_when(size: str, width: int, margin: int) -> None:
    day = wide(DAYS["paused"].table, size, width, margin, held=True)
    points, ((_, first), (second, end)) = day.drawing(), bars(day)
    assert points.now is not None and points.agreed is not None
    assert abs(first - points.now) <= 1 and abs(second - points.agreed[0]) <= 1
    seen, hours = over_the_lines(day), {label for _, label in points.ticks}
    assert abs(seen["16:32"].center().x() + 0.5 - (second + end) / 2) <= 1.5
    # In little room the hour beside it gives way. Its line stays.
    assert set(seen) == {"16:32", *hours} - ({"16"} if size == "window" else set())
    assert len([x for x in columns(picture(day), DAY.rule, 27) if x < second]) == 5
    dark = pixels(picture(day).copy(seen["16:32"]), DAY.ink)
    assert dark and not pixels(picture(day).copy(seen["14"]), DAY.ink), "it is in ink, and the hours are not"


@pytest.mark.parametrize("label", ["16:32", "12:32 pm"])
@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 900, 56)])
def test_wherever_a_pause_is_over_its_time_is_whole_and_touches_no_hour(
    label: str, size: str, width: int, margin: int
) -> None:
    table = DAYS["paused"].table
    day = wide(table, size, width, margin, held=True)
    for at in range((table.now or 0) + 60_000, table.end + 1, 7 * 60_000):
        day.set_table(table.model_copy(update={"agreed": Tick(at=at, label=label)}), held=True)
        seen = over_the_lines(day)
        time = seen.pop(label)
        assert time.left() >= 0 and time.right() < width - 2, at
        assert all(box.right() + 7 < time.left() or time.right() + 7 < box.left() for box in seen.values()), at


def test_while_nobody_can_say_where_the_day_stands_nothing_says_when_a_pause_is_over() -> None:
    """Cortex is not there. That is a pause of another kind, and the mark alone shows it."""

    day = wide(DAYS["paused"].table.model_copy(update={"now": None}), "window", 400, 24, held=True)
    assert bars(day) == [] and "16:32" not in over_the_lines(day) and "16" in over_the_lines(day)


@pytest.mark.parametrize("size", ["window", "page"])
@pytest.mark.parametrize("before", [0, 4])
def test_whoever_pauses_after_a_suggestion_sees_its_ring_beside_the_bars(size: str, before: int) -> None:
    """On the first of them it would be a keyhole."""

    width, margin = (400, 24) if size == "window" else (1200, 56)
    look, table = LOOKS[size], DAYS["two Macs"].table  # type: ignore[index]
    assert table.now is not None
    spoke = table.marks[-1].model_copy(update={"at": table.now - before * 60_000})
    day = wide(table.model_copy(update={"marks": (spoke,)}), size, width, margin, held=True)
    image, [(_, y)] = picture(day), day.drawing().marks
    middle = int(y - look.gap * 0.27)
    near = range(int(day.drawing().now or 0) - 3 * int(look.band), width - margin)
    dark = [x for x in near if image.pixelColor(x, middle).lightness() < 130]
    ends = [x for x in dark if x - 1 not in dark]
    assert len(ends) == 4, f"the two sides of a ring and two bars: {dark}"
    assert image.pixelColor((ends[0] + ends[1]) // 2, middle) == DAY.paper


def test_one_of_many_shows_only_lines() -> None:
    image = picture(wide(DAYS["two Macs"].table, "small", 112))
    seen = {image.pixelColor(x, y).rgb() for x in range(112) for y in (0, 1, 2, 25, 26)}
    assert seen == {DAY.paper.rgb()} and not pixels(image, DAY.mark)


# -- the names of the Macs ---------------------------------------------------


def names_in(day: Timetable) -> dict[str, QRect]:
    """What is written before the lines, and where."""

    begin = day.drawing().begin
    return {one.words: one.box for one in read(day.window()) if one.box.right() < begin}


def assert_named(day: Timetable) -> None:
    """Every Mac has its name before its line, on the edge where all text begins and in the
    middle of the height. The line begins after it."""

    lanes, drawing, seen = day._table.lanes, day.drawing(), names_in(day)
    image = picture(day)
    assert len(seen) == len(lanes)
    for lane, y, (said, box) in zip(lanes, drawing.lanes, seen.items(), strict=True):
        whole = lane.label
        assert said == whole or (said.endswith("…") and whole.startswith(said[:-1].rstrip())), said
        assert 0 <= box.left() - day._margin <= 2 and box.right() < drawing.begin - 8, said
        assert box.top() <= y - 3 and y + 2 <= box.bottom(), f"{said!r} is not on the height of its line"
        ruled = columns(image, DAY.lane, int(y))
        assert min(ruled) == drawing.begin and max(ruled) == day.width() - 1


@pytest.mark.parametrize("name", list(DAYS))
@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 1200, 56), ("page", 640, 24)])
def test_each_of_several_macs_has_its_name_before_its_line(
    name: str, size: str, width: int, margin: int
) -> None:
    table = DAYS[name].table
    day = wide(table, size, width, margin)
    drawing, reasons = day.drawing(), {part.text for part in table.underlined}
    if len(table.lanes) > 1:
        assert_named(day)
        assert list(names_in(day)) == [lane.label for lane in table.lanes] and not day.toolTip()
    else:
        assert drawing.begin == 0 and drawing.hours == (margin, width - margin), "one Mac needs no name"
        assert min(columns(picture(day), DAY.lane, int(drawing.lanes[0]))) == 0
    beyond = {one.words for one in read(day.window()) if one.box.top() > 30 and one.box.left() > drawing.begin}
    assert beyond <= reasons, "and nowhere else"


@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 860, 24)])
def test_a_name_stays_where_it_is_whatever_the_day_is_like(size: str, width: int, margin: int) -> None:
    """What the day looks like changes with every minute, and which line is which never does."""

    table = DAYS["two Macs"].table
    day = wide(table, size, width, margin)
    at_first, half = names_in(day), 30 * 60_000
    busy = tuple(
        Stroke(lane=index % 2, start=at, end=at + half)
        for index, at in enumerate(range(table.start, table.end, half))
    )
    others: list[dict[str, Any]] = [{"now": at} for at in range(table.start, table.end + 1, half)]
    others += [{"strokes": ()}, {"strokes": busy, "now": None, "marks": ()}]
    for other in others:
        day.set_table(table.model_copy(update=other))
        assert names_in(day) == at_first, other
        assert all(one.clear > 0.99 for one in read(day.window()) if one.words in at_first)


def named(*names: str) -> Table:
    """The day on two Macs, with other names."""

    table = DAYS["two Macs"].table
    lanes = tuple(
        lane.model_copy(update={"label": name}) for lane, name in zip(table.lanes, names, strict=True)
    )
    return table.model_copy(update={"lanes": lanes})


@pytest.mark.parametrize("names", [
    ("办公室的电脑", "家里的电脑"), ("王老师 iMac", "Mac 实验室"), ("iMac", "M"), ("حاسوب المكتب", "מחשב נייד"),
], ids=["Chinese", "mixed", "short", "from right to left"])
def test_a_name_in_any_script_has_its_place(names: tuple[str, str]) -> None:
    day = wide(named(*names), "window", 400, 24)
    assert_named(day)
    assert list(names_in(day)) == list(names) and not day.toolTip(), "nothing had to be cut"


@pytest.mark.parametrize(("size", "width", "margin", "most"), [("window", 400, 24, 96), ("page", 1440, 56, 160)])
def test_no_name_takes_the_room_of_the_hours(size: str, width: int, margin: int, most: int) -> None:
    long = "The <b>MacBook</b> Pro I carry around with me everywhere"
    day = wide(named(long, "Mac Studio"), size, width, margin)
    assert_named(day)
    said, other = names_in(day)
    assert said.endswith("…") and other == "Mac Studio"
    assert day.drawing().begin == margin + most + 12
    assert plain(day.toolTip()) == long, "for those who listen"
    day.set_table(named("MacBook Pro", "Mac Studio"))
    assert not day.toolTip()


def test_the_pointer_reads_the_whole_of_a_name_that_was_cut_and_only_there() -> None:
    long = "The <b>MacBook</b> Pro I carry around with me everywhere"
    day = wide(named(long, "Mac Studio"), "window", 400, 24)
    cut, whole = names_in(day).values()

    def read_at(point: QPoint) -> str:
        QToolTip.hideText()
        until(lambda: not QToolTip.isVisible())
        QApplication.sendEvent(day, QHelpEvent(QEvent.Type.ToolTip, point, day.mapToGlobal(point)))
        page = QTextDocument()
        page.setHtml(QToolTip.text() if QToolTip.isVisible() else "")
        return page.toPlainText()

    assert read_at(cut.center()) == long
    assert [read_at(point) for point in (whole.center(), QPoint(300, cut.center().y()))] == ["", ""]


# -- why something is underlined ----------------------------------------------


def crossed(day: Timetable, lane: float, box: QRect) -> list[tuple[float, float]]:
    """Where something passes the height at which words stand below this line."""

    drawing, spans = day.drawing(), []
    for line in drawing.lines:
        for one, other in pairwise(line):
            if one[1] == other[1] or min(one[1], other[1]) != lane:
                continue
            (above, top), (below, bottom) = sorted((one, other), key=lambda point: point[1])
            at = [above + (below - above) * (y - top) / (bottom - top) for y in (box.top(), box.bottom())]
            spans.append((min(at), max(at)))
    band = LOOKS[day._size].band
    return spans + ([(drawing.now - band / 2, drawing.now + band / 2)] if drawing.now is not None else [])


def under(day: Timetable, lane: float) -> list[Read]:
    """The words below the line of a Mac, from left to right."""

    begin = day.drawing().begin
    seen = [one for one in read(day.window()) if lane < one.box.top() < lane + 24 and one.box.left() > begin]
    return sorted(seen, key=lambda one: one.box.left())


def assert_words_stand_free(day: Timetable, lane: float) -> None:
    """Of the edges, of what crosses the line, and of each other."""

    words, (first, last) = under(day, lane), day.drawing().hours
    for one in words:
        assert first <= one.box.left() and one.box.right() <= last, one.words
        for begin, end in crossed(day, lane, one.box):
            assert end < one.box.left() - 4 or begin > one.box.right() + 4, f"{one.words!r} is crossed"
    for one, other in pairwise(words):
        assert one.box.right() + 5 < other.box.left(), f"{one.words!r} runs into {other.words!r}"


@pytest.mark.parametrize("name", [name for name, day in DAYS.items() if day.table.underlined])
def test_what_was_hard_is_underlined_and_says_why(name: str) -> None:
    """On a page. A window has only the line: its own sentence has the reason."""

    table = DAYS[name].table
    page, window = wide(table, "page", 1440, 56), wide(table, "window", 400, 24)
    said = {one.words: one for one in read(page.window())}
    for part, (begin, end, y, why) in zip(table.underlined, page.drawing().underlined, strict=True):
        assert why == part.text
        for x in (begin + 1, (begin + end) / 2, end - 2):
            assert picture(page).pixelColor(int(x), int(y)) == DAY.ink, "underlined from end to end"
        assert picture(page).pixelColor(int((begin + end) / 2), int(y) - 2) == DAY.paper, "apart from the line"
        box = said[why].box
        assert box.left() < end and box.right() > begin, f"{why!r} is not under its stretch"
        assert_words_stand_free(page, page.drawing().lanes[part.lane])
    assert not {one.words for one in read(window.window())} & {part.text for part in table.underlined}
    assert len(window.drawing().underlined) == len(table.underlined)


@pytest.mark.parametrize("width", [860, 1440], ids=["as the window opens", "in a wide one"])
def test_the_reason_can_be_read_under_the_stroke_of_an_ordinary_day(width: int) -> None:
    page = wide(DAYS["two Macs"].table, "page", width, 56)
    assert "the same error" in {one.words for one in read(page.window())}


def test_words_that_have_no_room_at_the_beginning_move_only_as_far_as_they_must() -> None:
    page = wide(DAYS["hard going"].table, "page", 951, 56)
    (_, first_end, _, first), (second_begin, _, _, second) = page.drawing().underlined
    said = {one.words: one.box for one in read(page.window())}
    now = page.drawing().now
    assert now is not None and abs(said[first].right() - first_end) <= 2, "they end with the stretch"
    assert 5 < now - LOOKS["page"].band / 2 - said[second].right() < 9, "up to the marker"
    assert said[second].left() < second_begin


def test_words_without_room_are_not_there() -> None:
    page = wide(DAYS["hard going"].table, "page", 831, 56)
    _, (*_, second) = page.drawing().underlined
    assert second not in {one.words for one in read(page.window())}
    assert f"Hard going from 14:21 to 14:58: {second}." in page._table.spoken, "but the sentence has them"


def test_the_line_is_as_heavy_as_the_day_says() -> None:
    table = DAYS["two Macs"].table
    day = wide(table, "page", 1200, 56)
    image, look = picture(day), LOOKS["page"]

    def width_at(moment: int) -> int:
        first, last = day.drawing().hours
        x = int(first + (moment - table.start) / (table.end - table.start) * (last - first))
        return sum(image.pixelColor(x, y).lightness() < 90 for y in range(40, 84))

    stay = max(table.strokes, key=lambda stroke: max(stroke.weight, default=0))
    heaviest = stay.weight.index(max(stay.weight))
    peak = stay.start + (stay.end - stay.start) * heaviest // (len(stay.weight) - 1)
    lightest = stay.weight.index(min(stay.weight))
    edge = stay.start + (stay.end - stay.start) * lightest // (len(stay.weight) - 1)
    assert width_at(peak) >= 2 * look.stroke - 1 > width_at(min(edge, stay.end - 60_000)) - 1
    even = wide(table.model_copy(update={"strokes": tuple(
        stroke.model_copy(update={"weight": ()}) for stroke in table.strokes
    )}), "page", 1200, 56)
    assert len(pixels(picture(even), DAY.ink)) < len(pixels(image, DAY.ink))


def after(day: Timetable, share: float) -> QImage:
    """How it looks after so much of the time it takes to draw itself. Then it goes on, but slowly."""

    run, long = day._drawn._run, 600_000
    assert run is not None
    run.setDuration(long)
    run.setCurrentTime(round(long * share))
    assert day._drawn.moving
    return day.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)


@pytest.mark.parametrize("stays", [5, 1])
def test_the_line_runs_from_where_the_day_began_to_where_it_is_now(stays: int) -> None:
    """Also if that is only a little: where there is no line, nobody could see how far it is."""

    table = DAYS["two Macs"].table
    assert len(table.strokes) == 5
    alone = {"strokes": table.strokes[:stays], "marks": (), "underlined": ()}
    day = wide(table.model_copy(update=alone), "window", 400, 24)
    whole = len(pixels(picture(day), DAY.ink))
    ends = [x for line in day.drawing().lines for x, _ in line]
    day.draw_itself(FirstLook({}), "2026-12-22")
    for share in (0.25, 0.5, 0.75):
        ink = [point.x() for point in pixels(after(day, share), DAY.ink)]
        assert abs(max(ink) - (min(ends) + (max(ends) - min(ends)) * share)) <= 3
    after(day, 0.9999)
    until(lambda: not day._drawn.moving)
    assert len(pixels(picture(day), DAY.ink)) == whole


def is_dark(image: QImage, x: int, y: int) -> bool:
    return image.pixelColor(x, y).lightness() < 128


def test_each_ring_comes_with_the_line_and_every_word_is_there_before_it() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    marks, ends = day.drawing().marks, [x for line in day.drawing().lines for x, _ in line]
    rings = [QRect(round(x) - 5, round(y) - 15, 10, 10) for x, y in marks]

    def there() -> tuple[set[str], list[bool]]:
        image = day.grab().toImage()
        seen = {one.words for one in read(day.window()) if one.contrast > 3}
        return seen, [any(is_dark(image.copy(ring), x, y) for x in range(10) for y in range(10)) for ring in rings]

    words, before = there()
    assert len(words) >= 8 and before == [True, True]
    day.draw_itself(FirstLook({}), "2026-12-22")
    first, second = [(x - min(ends)) / (max(ends) - min(ends)) for x, _ in marks]
    for share, seen in ((0.0, [False, False]), ((first + second) / 2, [True, False]), (0.99, [True, True])):
        after(day, share)
        assert there() == (words, seen), "a ring stands over the line, and never over nothing"


def test_with_less_motion_the_line_is_simply_there(stillness: None) -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    day.draw_itself(FirstLook({}), "2026-12-22")
    assert not day._drawn.moving and day._drawn.at == 1.0


def test_the_line_waits_until_somebody_looks() -> None:
    """The app lives in the menu bar: most documents come while no window is open."""

    kept: dict[str, str] = {}
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    window = day.window()
    window.hide()
    day.draw_itself(FirstLook(kept), "2026-12-22")
    day.draw_itself(FirstLook(kept), "2026-12-23")
    assert kept == {} and not day._drawn.moving, "nobody has seen it"
    window.show()
    assert day._drawn.moving and list(kept.values()) == ["2026-12-23"]
    until(lambda: not day._drawn.moving)
    window.hide()
    window.show()
    day.draw_itself(FirstLook(kept), "2026-12-23")
    assert not day._drawn.moving, "once a day"


def test_the_picture_follows_the_size_the_screen_and_the_day(monkeypatch: pytest.MonkeyPatch) -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    high = day.height()
    assert day._layer.picture().size().toTuple() == (400, high)
    day.resize(320, high)
    assert day._layer.picture().size().toTuple() == (320, high)
    monkeypatch.setattr(day, "devicePixelRatioF", lambda: 2.0)
    fine = day._layer.picture()
    assert fine.size().toTuple() == (640, 2 * high) and fine.devicePixelRatio() == 2, "a finer screen"
    theme().show("night")
    assert day._layer.picture().cacheKey() != fine.cacheKey()


def test_at_rest_the_day_is_drawn_once() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    picture(day)
    layer = day._layer.picture().cacheKey()
    with counted() as count:
        assert not day.set_table(DAYS["two Macs"].table)
        pump(20)
    assert count.paints == 0
    day.update()
    picture(day)
    assert day._layer.picture().cacheKey() == layer, "a repaint only copies the picture"
    theme().show("night")
    assert day._layer.picture().cacheKey() != layer


def test_another_mac_makes_the_day_higher() -> None:
    day = Timetable(DAYS["one Mac"].table, "window", margin=24)
    shown(day, height=400)
    before = day.height()
    day.set_table(DAYS["three Macs"].table)
    pump()
    assert day.height() == before + 2 * 46
    assert spoken(day) == DAYS["three Macs"].table.spoken


def test_the_day_is_a_picture_with_a_sentence() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    assert role(day) is QAccessible.Role.Graphic
    assert spoken(day) == DAYS["two Macs"].table.spoken


def test_the_hours_over_a_list_stay_inside() -> None:
    hours = Hours(DAYS["day ended"].table)
    window = shown(hours, width=560)
    image = picture(window)
    inked = [point.x() for point in pixels(image, DAY.ink_3)]
    assert inked and min(inked) >= 24 and max(inked) <= 560 - 24
    with counted() as count:
        hours.set_table(DAYS["day ended"].table)
        pump()
    assert count.paints == 0
    hours.set_table(DAYS["two Macs"].table)
    assert picture(window) != image, "other hours"


def test_the_hours_move_when_only_the_end_of_the_day_does() -> None:
    """Somebody works past midnight. The hours are the same, and stand closer."""

    table = DAYS["two Macs"].table
    longer = table.model_copy(update={"end": table.end + 2 * 3_600_000})
    hours, fresh = Hours(table), Hours(longer)
    shown(hours, fresh, width=560)
    before = picture(hours)
    hours.set_table(longer)
    assert picture(hours) == picture(fresh) != before
