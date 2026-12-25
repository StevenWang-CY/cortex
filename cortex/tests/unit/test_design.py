"""One source for colours, type and motion, and colours people can read."""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from typing import Any

import pytest
import yaml

from cortex.libs.design.timetable import JOIN_MS, STEEP, SWELL, Frame, lay_out
from cortex.libs.schemas.views import Lane, Stroke, Timetable
from cortex.scripts import sync_design
from cortex.scripts.generate_view_contracts import FRAMES

DESIGN: dict[str, Any] = yaml.safe_load(sync_design.SOURCE.read_text(encoding="utf-8"))
PALETTES = list(DESIGN["palette"])


def test_every_surface_has_the_current_tokens() -> None:
    assert sync_design.main(["--check"]) == 0


def luminance(oklch: list[float]) -> float:
    parts = [part / 255 for part in sync_design.srgb(*oklch)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(kind: str, one: str, other: str) -> float:
    palette = DESIGN["palette"][kind]
    low, high = sorted((luminance(palette[one]), luminance(palette[other])))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("kind", PALETTES)
@pytest.mark.parametrize("ground", ["paper", "sheet"])
def test_text_can_be_read(kind: str, ground: str) -> None:
    for role, least in (("ink", 7.0), ("ink_2", 4.5), ("ink_3", 4.5), ("stop", 4.5), ("lane", 3.0)):
        assert contrast(kind, role, ground) >= least, f"{role} on {ground}, {kind}"
    assert contrast(kind, "on_mark", "mark") >= 7


@pytest.mark.parametrize("kind", PALETTES)
def test_whoever_asks_the_system_for_contrast_gets_more_of_it(kind: str) -> None:
    for name, its in DESIGN["contrast"].items():
        assert contrast(kind, its, "paper") > contrast(kind, name, "paper"), name
        day, night = (sync_design.with_contrast(DESIGN, one)[name] for one in ("day", "night"))
        assert {"day": day, "night": night}[kind] == DESIGN["palette"][kind][its]


def test_known_colours_convert() -> None:
    assert sync_design.srgb(100, 0, 0) == (255, 255, 255)
    assert sync_design.srgb(62.796, 0.25768, 29.234) == (255, 0, 0)
    with pytest.raises(ValueError, match="outside sRGB"):
        sync_design.srgb(70, 0.4, 150)


# -- the timetable ----------------------------------------------------------

MINUTE = 60_000
FRAME = Frame(width=600, top=10, gap=40)


def table(*strokes: tuple[int, int, int]) -> Timetable:
    return Timetable(
        start=0, end=600 * MINUTE, spoken="", lanes=(Lane(label="a"), Lane(label="b")),
        strokes=tuple(Stroke(lane=n, start=a * MINUTE, end=b * MINUTE) for n, a, b in strokes),
    )


def test_a_change_of_macs_is_one_movement() -> None:
    (line,) = lay_out(table((0, 0, 100), (1, 130, 200)), FRAME).lines
    assert line == [(0, 10), (100, 10), (130, 50), (200, 50)]


def test_a_quick_change_still_leans() -> None:
    (line,) = lay_out(table((0, 0, 100), (1, 100, 200)), FRAME).lines
    assert line[1:3] == [(88, 10), (112, 50)]


def test_without_room_between_the_macs_there_are_the_hours_at_least() -> None:
    drawing = lay_out(table((0, 0, 100), (1, 100, 200)), replace(FRAME, gap=0, stroke=4))
    assert drawing.hours == (0, 600) and drawing.bodies == [[
        (0, 8), (100, 8), (100, 8), (200, 8), (200, 12), (100, 12), (100, 12), (0, 12),
    ]]


def test_a_long_way_is_a_break() -> None:
    late = 100 + JOIN_MS // MINUTE + 1
    assert len(lay_out(table((0, 0, 100), (1, late, late + 50)), FRAME).lines) == 2


def test_lines_never_run_backwards() -> None:
    for a, b, c in itertools.product((1, 5, 30), (0, 3, 20), (1, 4, 40)):
        drawing = lay_out(table((0, 100, 100 + a), (1, 100 + a + b, 100 + a + b + c), (0, 100 + a + b + c, 300)), FRAME)
        for line in drawing.lines:
            across = [x for x, _ in line]
            assert across == sorted(across), (a, b, c)


def test_the_outline_never_runs_backwards_either() -> None:
    """However heavy the line is, and however short a stay between two others."""

    for a, b, c, gap in itertools.product((1, 5, 30), (0, 3, 20), (1, 4, 40), (14, 40)):
        day = table((0, 100, 100 + a), (1, 100 + a + b, 100 + a + b + c), (0, 100 + a + b + c, 300))
        heavy = tuple(stay.model_copy(update={"weight": (100, 100, 100)}) for stay in day.strokes)
        for body in lay_out(day.model_copy(update={"strokes": heavy}), replace(FRAME, gap=gap, stroke=5)).bodies:
            half = len(body) // 2
            for side in (body[:half], body[half:][::-1]):
                across = [x for x, _ in side]
                assert across == sorted(across), (a, b, c, gap)


def test_a_line_has_its_usual_width_where_it_leans() -> None:
    """How heavy it is says how somebody stayed, and between two Macs they were at none."""

    day = table((0, 0, 100), (1, 130, 230))
    heavy = tuple(stay.model_copy(update={"weight": (100, 100, 100)}) for stay in day.strokes)
    (body,) = lay_out(day.model_copy(update={"strokes": heavy}), replace(FRAME, stroke=4)).bodies
    half = len(body) // 2
    tall = [low[1] - high[1] for high, low in zip(body[:half], body[half:][::-1], strict=True)]
    assert tall == [10, 10, 4, 4, 10, 10]


SHORT = [
    (stay, way, scale, FRAMES[size]) for stay, way, scale, size in
    itertools.product((1, 3, 8, 20), (0, 3, 20), (0.6, 2), ("page", "window", "popup"))
]
"""How long somebody was at the second Mac, how far away that is, and how wide the hours are."""


@pytest.mark.parametrize(("stay", "way", "scale", "size"), SHORT)
def test_a_short_stay_makes_no_lean_thinner(stay: int, way: int, scale: float, size: Frame) -> None:
    """Whatever its weight. Measured across, on the way there and on the way back."""

    first, back = 100 + way, 100 + 2 * way + stay
    day = table((0, 0, 100), (1, first, first + stay), (0, back, back + 100))
    heavy = tuple(one.model_copy(update={"weight": (100,) * 9}) for one in day.strokes)
    frame = replace(size, width=600 * scale, left=0, right=0)
    drawing = lay_out(day.model_copy(update={"strokes": heavy}), frame)
    (line,), (body,) = drawing.lines, drawing.bodies
    for (left, up), (right, down) in (line[1:3], line[3:5]):
        steep = abs(down - up) / math.hypot(right - left, down - up)
        for part in (0.3, 0.5, 0.7):
            wide = _across(body, left + (right - left) * part, up + (down - up) * part)
            assert wide * steep == pytest.approx(size.stroke, abs=0.02)


def _across(body: list[tuple[float, float]], x: float, y: float) -> float:
    """From one edge of the outline to the other, on both sides of this point in it."""

    edges = [
        a + (b - a) * (y - up) / (down - up)
        for (a, up), (b, down) in itertools.pairwise([*body, body[0]]) if min(up, down) <= y < max(up, down)
    ]
    return min(edge for edge in edges if edge > x) - max(edge for edge in edges if edge < x)


@pytest.mark.parametrize(("there", "on"), [(44, 0), (0, 44), (0, 0), (44, 44)])
def test_whoever_only_passes_by_at_a_mac_leaves_no_spike_there(there: int, on: int) -> None:
    """On the way from the first to the third, slowly to the one in between and at once from it, or the
    other way round."""

    for scale, size in itertools.product((0.2, 0.6, 2), ("page", "window", "popup")):
        frame = replace(FRAMES[size], width=600 * scale, left=0, right=0)
        day = table((0, 0, 100), (1, 100 + there, 101 + there), (2, 101 + there + on, 300))
        (line,), (body,) = (lay_out(day, frame).lines, lay_out(day, frame).bodies)
        (left, y), (right, _) = line[2:4]
        middle, half = (left + right) / 2, frame.stroke / 2
        near = [(x, at) for x, at in body if frame.top + half < at < frame.top + 2 * frame.gap - half]
        assert near and all(abs(at - y) <= half + 0.01 and abs(x - middle) <= half + 3 for x, at in near)


@pytest.mark.parametrize("width", [0, 1, 5, 40])
def test_a_day_in_hardly_any_room_stays_between_its_lines(width: int) -> None:
    """There the way to another Mac and the way back are two walls, which never meet."""

    day = table((0, 0, 100), (1, 100, 103), (0, 103, 110), (1, 112, 300), (0, 301, 302))
    heavy = tuple(one.model_copy(update={"weight": (100, 0, 100)}) for one in day.strokes)
    frame = replace(FRAMES["popup"], width=width, left=0, right=0)
    drawing = lay_out(day.model_copy(update={"strokes": heavy}), frame)
    far = frame.stroke / 2 * (1 + SWELL) + 0.01
    for x, y in drawing.bodies[0]:
        assert -2 <= x <= width + 12 and frame.top - far <= y <= frame.top + frame.gap + far


@pytest.mark.parametrize(("stay", "way", "scale", "size"), SHORT)
def test_beside_a_lean_the_weight_comes_slowly(stay: int, way: int, scale: float, size: Frame) -> None:
    """On a stay of a few minutes it would stand up like a thorn."""

    first, back = 100 + way, 100 + 2 * way + stay
    day = table((0, 0, 100), (1, first, first + stay), (0, back, back + 100))
    heavy = tuple(one.model_copy(update={"weight": (100,) * 9}) for one in day.strokes)
    frame = replace(size, width=600 * scale, left=0, right=0)
    drawing = lay_out(day.model_copy(update={"strokes": heavy}), frame)
    (_, _, (left, y), (right, _), *_), (body,) = drawing.lines[0], drawing.bodies
    outside = max(at - y for _, at in body)
    half = size.stroke / 2
    assert -0.01 <= outside - half <= min(SWELL * half, STEEP * (right - left) / 2) + 0.01


# -- the names before the lines ---------------------------------------------


def test_the_names_of_several_macs_have_a_column_of_their_own() -> None:
    day, frame = table((0, 0, 600)), replace(FRAME, left=20, right=30)
    alone = day.model_copy(update={"lanes": day.lanes[:1]})
    assert lay_out(day, frame).begin == lay_out(alone, replace(frame, names=(70,))).begin == 0
    named = lay_out(day, replace(frame, names=(50.2, 70.4)))
    assert (named.room, named.begin, named.hours) == (71, 20 + 71 + 12, (103, 570))
    assert named.lines == [[(103, 10), (570, 10)]], "the first hour is where the lines begin"
    assert lay_out(day, frame).hours == lay_out(alone, replace(frame, names=(70,))).hours == (20, 570)


@pytest.mark.parametrize(("width", "room"), [(400, 96), (600, 144), (1_440, 160)])
def test_a_long_name_does_not_take_the_room_of_the_hours(width: int, room: int) -> None:
    assert lay_out(table(), replace(FRAME, width=width, names=(40, 900))).room == room


def test_one_weight_for_a_whole_stay_says_nothing_about_how_it_changes() -> None:
    day, frame = table((0, 0, 100)), replace(FRAME, stroke=5)

    def bodies(*weight: int) -> object:
        stay = day.strokes[0].model_copy(update={"weight": weight})
        return lay_out(day.model_copy(update={"strokes": (stay,)}), frame).bodies

    assert bodies(80) == bodies() != bodies(80, 80)
