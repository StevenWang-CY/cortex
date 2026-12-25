"""The lines of what the camera has read today, as they are drawn."""

from __future__ import annotations

from typing import Any

from cortex.apps.desktop_shell.ui.curves import FIVE_MS, Curves
from cortex.libs.schemas.views import Curve, SeenDay
from cortex.scripts.desktop_scenes.camera import view_of
from cortex.tests.support.desktop import counted, pump, shown

HOUR = 12 * FIVE_MS


def a_day(*heights: int | None, usual: int = 50, curves: int = 1) -> SeenDay:
    curve = Curve(name="Pulse", said="70 a minute", usual=usual, heights=heights)
    return SeenDay(start=0, end=10 * HOUR, first=2 * HOUR, curves=(curve,) * curves, note="")


def drawn(day: SeenDay) -> Curves:
    curves = Curves(margin=16)
    curves.setFixedWidth(632)
    curves.tell(day)
    shown(curves, width=700, height=400)
    return curves


def lines(curves: Curves, day: SeenDay) -> list[list[tuple[float, float]]]:
    return [
        [(round(point.x(), 2), round(point.y(), 2)) for point in line]
        for line in curves._lines(day.curves[0], 0.0)
    ]


def test_each_five_minutes_stand_in_their_middle_over_the_hours() -> None:
    day = a_day(0, 50, 100)
    curves = drawn(day)
    [line] = lines(curves, day)
    # Ten hours over 600 pixels: five minutes are five of them, and the first begin at 16 + 120.
    assert [x for x, _ in line] == [138.5, 143.5, 148.5]
    assert [y for _, y in line] == [48.0, 24.0, 0.0]
    assert curves.across(0) == 16 and curves.across(10 * HOUR) == 616


def test_a_line_goes_on_over_ten_minutes_and_breaks_at_a_quarter_of_an_hour() -> None:
    curves = drawn(a_day(50, 50))
    assert len(lines(curves, a_day(50, None, None, 50))) == 1
    assert [len(line) for line in lines(curves, a_day(50, 50, None, None, None, 50))] == [2, 1]
    assert lines(curves, a_day(None, None)) == []


def test_more_lines_need_more_room_and_none_needs_none() -> None:
    heights = [drawn(a_day(50, 50, curves=many)).sizeHint().height() for many in (1, 2, 3)]
    assert heights[2] - heights[1] == heights[1] - heights[0] > 60
    assert Curves().sizeHint().height() < 40


def test_the_same_again_paints_nothing_and_the_same_with_more_does() -> None:
    """The page is told anew every few seconds, and a line grows every five minutes."""

    day: Any = view_of("a day of it").today
    curves = drawn(day)
    pump()
    with counted() as count:
        curves.tell(day.model_copy())
        pump()
    assert count.paints == 0, count.who
    with counted() as count:
        curves.tell(day.model_copy(update={"end": day.end + HOUR}))
        pump()
    assert count.paints and not count.layouts
