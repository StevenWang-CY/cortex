"""How things move: as long as the design says, the way it says, and not at all when nobody looks."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QVariantAnimation
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme import tokens
from cortex.apps.desktop_shell.theme.motion import FirstLook, Slide
from cortex.tests.support.desktop import counted, pump, shown, until


def sliding(at: float = 0.0) -> tuple[Slide, list[float], QWidget]:
    part = QWidget()
    part.setFixedSize(20, 20)
    seen: list[float] = []
    slide = Slide(part, seen.append, at=at)
    shown(part)
    return slide, seen, part


def after(slide: Slide, share: float) -> float:
    """Where it is after this share of its time."""

    run = slide._run
    assert isinstance(run, QVariantAnimation)
    run.pause()
    run.setCurrentTime(round(run.duration() * share))
    return slide.at


@pytest.mark.parametrize(("how", "milliseconds"), [
    ("settle", tokens.SETTLE_MS), ("leave", tokens.LEAVE_MS), ("draw", tokens.DRAW_MS),
])
def test_it_takes_as_long_as_the_design_says(how: str, milliseconds: int) -> None:
    slide, _, part = sliding()
    getattr(slide, how)(1.0)
    assert slide._run is not None and slide._run.duration() == milliseconds
    assert part.isVisible() and tokens.LEAVE_MS < tokens.SETTLE_MS < tokens.DRAW_MS


def test_what_arrives_is_quick_and_then_gentle() -> None:
    slide, _, part = sliding()
    slide.settle(1.0)
    way = [after(slide, step / 20) for step in range(21)]
    assert way == sorted(way) and way[0] == 0 and way[-1] == 1, "it never goes back or too far"
    assert way[5] > 0.75, "most of the way in the first quarter"
    steps = [there - here for here, there in zip(way, way[1:], strict=False)]
    assert steps[1:] == sorted(steps[1:], reverse=True), "slower and slower"
    assert part.isVisible()


@pytest.mark.parametrize(("how", "here", "there"), [("leave", 1.0, 0.0), ("draw", 0.0, 1.0)])
def test_what_leaves_and_what_is_drawn_goes_at_one_pace(how: str, here: float, there: float) -> None:
    slide, _, part = sliding(at=here)
    getattr(slide, how)(there)
    way = [here + (there - here) * share for share in (0, 0.25, 0.5, 0.75)]
    assert [after(slide, share) for share in (0, 0.25, 0.5, 0.75)] == pytest.approx(way, abs=0.01)
    assert part.isVisible()


def test_told_something_else_on_its_way_it_goes_there_from_where_it_is() -> None:
    slide, seen, part = sliding()
    arrived: list[str] = []
    slide.settle(1.0, then=lambda: arrived.append("there"))
    until(lambda: 0.1 < slide.at < 1)
    turned = slide.at
    seen.clear()
    slide.leave(0.0, then=lambda: arrived.append("back"))
    until(lambda: not slide.moving)
    assert arrived == ["back"] and slide.at == 0
    assert max(seen) <= turned + 1e-6 and seen == sorted(seen, reverse=True) and part.isVisible()


def test_a_jump_ends_what_was_under_way() -> None:
    slide, seen, part = sliding()
    arrived: list[str] = []
    slide.settle(1.0, then=lambda: arrived.append("there"))
    until(lambda: slide.at > 0.1)
    slide.jump(0.05)
    seen.clear()
    pump(20)
    assert slide.at == 0.05 and not slide.moving and seen == [] and arrived == [] and part.isVisible()


def test_what_nobody_sees_and_what_is_there_already_does_not_move() -> None:
    slide, _, part = sliding()
    arrived: list[str] = []
    part.hide()
    slide.settle(1.0, then=lambda: arrived.append("unseen"))
    assert slide.at == 1 and not slide.moving
    part.show()
    slide.settle(1.0, then=lambda: arrived.append("there"))
    assert not slide.moving and arrived == ["unseen", "there"]


def test_with_less_motion_everything_is_simply_there(stillness: None) -> None:
    slide, seen, part = sliding()
    for how, goal in (("settle", 1.0), ("leave", 0.0), ("draw", 1.0)):
        getattr(slide, how)(goal)
        assert slide.at == goal and not slide.moving
    assert seen == [1.0, 0.0, 1.0] and part.isVisible()


def test_once_there_nothing_runs() -> None:
    slide, _, part = sliding()
    slide.settle(1.0)
    until(lambda: not slide.moving)
    pump(5)
    with counted() as count:
        pump(20)
    assert (count.paints, count.timers) == (0, 0) and part.isVisible()


# -- once a day -------------------------------------------------------------


def test_the_line_draws_itself_once_a_day() -> None:
    kept: dict[str, str] = {}
    assert FirstLook(kept).at("2026-12-22")
    assert not FirstLook(kept).at("2026-12-22"), "not after a restart either"
    assert FirstLook(kept).at("2026-12-23")
