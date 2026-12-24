"""The day as lines, drawn where the contract says, and drawn once."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QAccessible, QImage

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.theme.palette import DAY, theme
from cortex.apps.desktop_shell.ui.timetable import LOOKS, Hours, Timetable, height_of
from cortex.libs.schemas.views import DayView, Stroke, Underline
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
    assert image.pixelColor(2, upper) == DAY.lane and image.pixelColor(397, upper) == DAY.lane, (
        "a Mac's line runs from edge to edge"
    )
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


def test_paused_the_marker_parts_into_two_bars() -> None:
    day = wide(DAYS["paused"].table, "window", 400, 24, held=True)
    image = picture(day)
    assert not pixels(image, DAY.mark)
    bars = columns(image, DAY.ink, 26)
    gaps = [there for here, there in zip(bars, bars[1:], strict=False) if there - here > 1]
    assert len(gaps) == 1, f"not two bars: {bars}"
    assert day.set_table(DAYS["paused"].table) and pixels(picture(day), DAY.mark), "resumed"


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

    seen = [one for one in read(day.window()) if lane < one.box.top() < lane + 24]
    return sorted(seen, key=lambda one: one.box.left())


def assert_names_stand_free(day: Timetable, names: list[str]) -> None:
    """Every Mac is named under its line, inside the margins, and nothing crosses the words."""

    facts = {part.text for part in day._table.underlined}
    for name, lane in zip(names, day.drawing().lanes, strict=True):
        words = [one for one in under(day, lane) if one.words not in facts]
        assert len(words) == 1, f"{name!r} is not under its line"
        said = words[0].words
        assert said == name or (said.endswith("…") and name.startswith(said[:-1])), said
        assert_words_stand_free(day, lane)


def assert_words_stand_free(day: Timetable, lane: float) -> None:
    """Of the edges, of what crosses the line, and of each other."""

    words = under(day, lane)
    for one in words:
        assert day._margin - 1 <= one.box.left() and one.box.right() <= day.width() - day._margin + 1, one.words
        for begin, end in crossed(day, lane, one.box):
            assert end < one.box.left() - 4 or begin > one.box.right() + 4, f"{one.words!r} is crossed"
    for one, other in pairwise(words):
        assert one.box.right() + 5 < other.box.left(), f"{one.words!r} runs into {other.words!r}"


@pytest.mark.parametrize("name", list(DAYS))
@pytest.mark.parametrize("size", ["window", "page"])
def test_nothing_crosses_a_name(name: str, size: str) -> None:
    view = DAYS[name]
    width, margin = (400, 24) if size == "window" else (1200, 56)
    held = view.quieted is not None and view.quieted.kind != "quiet"
    day = wide(view.table, size, width, margin, held=held)
    if len(view.table.lanes) < 2:
        facts = {part.text for part in view.table.underlined}
        assert {one.words for one in read(day.window()) if one.box.top() > 30} <= facts, "one Mac needs no name"
        return
    assert_names_stand_free(day, [
        f"{lane.label}, {lane.note}" if size == "page" and lane.note else lane.label
        for lane in view.table.lanes
    ])


@pytest.mark.parametrize(("size", "width", "margin"), [("window", 400, 24), ("page", 640, 24)])
def test_a_name_stands_at_the_right_end_where_it_can(size: str, width: int, margin: int) -> None:
    """As near to the last hour as it can without cutting its line."""

    day = wide(DAYS["two Macs"].table, size, width, margin)
    for lane in day.drawing().lanes:
        assert 1 <= width - margin - under(day, lane)[-1].box.right() <= 4
    late = wide(DAYS["day ended"].table, size, width, margin)
    first = under(late, late.drawing().lanes[1])[0]
    assert 1 <= first.box.left() - margin <= 4, "or at the left end, if the evening is in its way"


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
    page = wide(DAYS["hard going"].table, "page", 860, 56)
    (_, first_end, _, first), (second_begin, _, _, second) = page.drawing().underlined
    said = {one.words: one.box for one in read(page.window())}
    now = page.drawing().now
    assert now is not None and abs(said[first].right() - first_end) <= 2, "they end with the stretch"
    assert 5 < now - LOOKS["page"].band / 2 - said[second].right() < 9, "up to the marker"
    assert said[second].left() < second_begin


def test_words_without_room_are_not_there() -> None:
    page = wide(DAYS["hard going"].table, "page", 740, 56)
    _, (*_, second) = page.drawing().underlined
    assert second not in {one.words for one in read(page.window())}
    assert f"{second.capitalize()}, from 14:21 to 14:58." in page._table.spoken, "but the sentence has them"


def test_the_line_is_as_heavy_as_the_day_says() -> None:
    table = DAYS["two Macs"].table
    day = wide(table, "page", 1200, 56)
    image, look = picture(day), LOOKS["page"]

    def width_at(moment: int) -> int:
        x = int(56 + (moment - table.start) / (table.end - table.start) * (1200 - 2 * 56))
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


def test_a_name_goes_under_an_underline_before_it_is_cut() -> None:
    """The way to the other Mac is on one side, now on the other, and the morning was hard."""

    day = DAYS["two Macs"].table
    hour = 3_600_000
    table = day.model_copy(update={
        "strokes": (
            Stroke(lane=0, start=day.start, end=day.start + 4 * hour),
            Stroke(lane=1, start=day.start + 4 * hour, end=day.end - hour),
        ),
        "underlined": (Underline(
            lane=0, start=day.start + hour, end=day.start + 2 * hour, text="the same error for an hour"
        ),),
        "now": day.end - hour, "marks": (),
    })
    for width in range(240, 420, 6):
        drawn = wide(table, "window", width, 24)
        assert_names_stand_free(drawn, ["MacBook Pro", "Mac Studio"])
        assert not drawn.toolTip(), f"cut at {width}"


def named(*names: str) -> Table:
    """The day on two Macs, with other names."""

    table = DAYS["two Macs"].table
    lanes = tuple(
        lane.model_copy(update={"label": name}) for lane, name in zip(table.lanes, names, strict=True)
    )
    return table.model_copy(update={"lanes": lanes})


@pytest.mark.parametrize("names", [
    ("办公室的电脑", "家里的笔记本电脑"), ("王老师 iMac", "实验室的 Mac Studio"), ("iMac", "M"),
], ids=["Chinese", "mixed", "short"])
def test_a_name_in_any_script_finds_its_place(names: tuple[str, str]) -> None:
    """A Chinese letter is twice as wide as a Latin one."""

    day = wide(named(*names), "window", 400, 24)
    assert_names_stand_free(day, list(names))
    assert not day.toolTip(), "nothing had to be cut"


def test_a_name_with_no_room_at_either_end_stands_in_the_middle() -> None:
    """Away from this Mac just after nine, and back just before now."""

    day = DAYS["two Macs"].table
    hour = 3_600_000
    leaves, returns = day.start + hour, day.end - hour
    table = day.model_copy(update={
        "strokes": (
            Stroke(lane=1, start=day.start, end=leaves), Stroke(lane=0, start=leaves, end=returns),
            Stroke(lane=1, start=returns, end=day.end - hour // 4),
        ),
        "now": day.end - hour // 4, "marks": (),
    })
    drawn = wide(table, "window", 400, 24)
    assert_names_stand_free(drawn, ["MacBook Pro", "Mac Studio"])
    assert not drawn.toolTip(), "nothing had to be cut"


def test_a_name_that_finds_no_place_is_cut_and_told_in_full_under_the_pointer() -> None:
    long, short = "The <b>MacBook</b> Pro I carry around with me everywhere", "Mac Studio"
    day = wide(named(long, short), "window", 400, 24)
    assert_names_stand_free(day, [long, short])
    assert plain(day.toolTip()) == long
    day.set_table(named("MacBook Pro", short))
    assert not day.toolTip()


def test_where_everything_is_crossed_the_name_stands_over_the_lines() -> None:
    """Somebody who changes Macs twice an hour, all day."""

    day = DAYS["two Macs"].table
    half = 30 * 60_000
    strokes = tuple(
        Stroke(lane=index % 2, start=at, end=at + half)
        for index, at in enumerate(range(day.start, day.end, half))
    )
    busy = wide(day.model_copy(update={"strokes": strokes, "now": None, "marks": ()}), "window", 400, 24)
    seen = {one.words: one for one in read(busy.window())}
    assert seen["MacBook Pro"].clear > 0.97, "the line lies over the name"


def test_the_line_draws_itself_from_left_to_right() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    whole = len(pixels(picture(day), DAY.ink))
    day.draw_itself(FirstLook({}), "2026-12-22")
    until(lambda: 0.2 < day._drawn.at < 0.9)
    now = day.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    ink = [point.x() for point in pixels(now, DAY.ink)]
    assert 0 < len(ink) < whole and max(ink) < 400 * 0.97, "the evening is not there yet"
    seen = []
    until(lambda: seen.append(day._drawn.at) or not day._drawn.moving)
    assert seen == sorted(seen)
    assert len(pixels(picture(day), DAY.ink)) == whole


def is_dark(image: QImage, x: int, y: int) -> bool:
    return image.pixelColor(x, y).lightness() < 128


def test_only_the_line_draws_itself_and_all_else_is_there() -> None:
    day = wide(DAYS["two Macs"].table, "window", 400, 24)
    rings = [QRect(round(x) - 5, round(y) - 15, 10, 10) for x, y in day.drawing().marks]

    def there() -> tuple[set[str], list[bool]]:
        image = picture(day)
        seen = {one.words for one in read(day.window()) if one.contrast > 3}
        return seen, [any(is_dark(image.copy(ring), x, y) for x in range(10) for y in range(10)) for ring in rings]

    before = there()
    day.draw_itself(FirstLook({}), "2026-12-22")
    run = day._drawn._run
    assert run is not None
    run.setDuration(600_000)
    now = there()
    assert day._drawn.moving and day._drawn.at < 0.2
    assert now == before and len(before[0]) >= 8 and before[1] == [True] * len(rings) != []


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
