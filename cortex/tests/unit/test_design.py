"""One source for colours, type and motion, and colours people can read."""

from __future__ import annotations

import itertools
from dataclasses import replace
from typing import Any

import pytest
import yaml

from cortex.libs.design.timetable import JOIN_MS, Frame, lay_out
from cortex.libs.schemas.views import Lane, Stroke, Timetable
from cortex.scripts import sync_design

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


def test_one_weight_for_a_whole_stay_says_nothing_about_how_it_changes() -> None:
    day, frame = table((0, 0, 100)), replace(FRAME, stroke=5)

    def bodies(*weight: int) -> object:
        stay = day.strokes[0].model_copy(update={"weight": weight})
        return lay_out(day.model_copy(update={"strokes": (stay,)}), frame).bodies

    assert bodies(80) == bodies() != bodies(80, 80)
