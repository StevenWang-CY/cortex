"""Rings that fill one after the other, and a dot that runs along a line."""

from __future__ import annotations

from dataclasses import replace

import pytest
import shiboken6
from PySide6.QtGui import QAccessible, QImage

from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, theme
from cortex.apps.desktop_shell.ui.breath import Breath, Moment, Phase, moment
from cortex.apps.desktop_shell.ui.stops import Stop, Stops
from cortex.tests.support.desktop import (
    Painted,
    assert_nothing_clipped,
    assert_readable,
    counted,
    inked,
    picture,
    pixels,
    plain,
    pump,
    role,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read

STEPS = [
    Stop("docs", "Open str.split in the Python docs", "docs.python.org"),
    Stop("file", "Show parser.py, line 88", "VS Code"),
    Stop("third", "Go to the tests"),
]


def stops(filling: str = "open") -> Stops:
    made = Stops("What it changes")
    made.set_stops([replace(step, filling=filling) for step in STEPS])  # type: ignore[arg-type]
    shown(made)
    return made


def watch(made: Stops) -> list[tuple[float, ...]]:
    """How full the rings are, from now until nothing moves."""

    seen: list[tuple[float, ...]] = []

    def rest() -> bool:
        seen.append(tuple(row.ring.at for row in made.steps))
        return not any(row.ring.moving for row in made.steps)

    until(rest)
    return seen


def test_rings_fill_one_after_the_other() -> None:
    made = stops()
    made.set_stops([replace(step, filling="full") for step in STEPS])
    for first, second, third in watch(made):
        assert second == 0 or first == 1, "the second began before the first was full"
        assert third == 0 or second == 1
    assert [row.ring.at for row in made.steps] == [1, 1, 1]


def test_and_empty_in_the_opposite_order() -> None:
    made = stops("full")
    made.set_stops([replace(step, filling="open") for step in STEPS])
    for first, second, third in watch(made):
        assert second == 1 or third == 0, "the second emptied before the last was empty"
        assert first == 1 or second == 0
    assert [row.ring.at for row in made.steps] == [0, 0, 0]


def test_a_change_of_mind_on_the_way_ends_where_it_should() -> None:
    made = stops()
    made.set_stops([replace(step, filling="full") for step in STEPS])
    until(lambda: 0 < made.steps[0].ring.at < 1)
    made.set_stops(STEPS)
    watch(made)
    assert [row.ring.at for row in made.steps] == [0, 0, 0]


def test_one_ring_moves_at_a_time_whatever_comes_in_between() -> None:
    made = stops()
    first, second, third = STEPS
    made.set_stops([replace(first, filling="full"), replace(second, filling="full"), third])
    until(lambda: made.steps[1].ring.at > 0.1)
    made.set_stops([first, replace(second, filling="full"), third])
    waits = made.steps[1].ring.at
    for one, two, _ in watch(made):
        assert two == waits or one == 0, "the second went on while the first was emptied"
    assert [row.ring.at for row in made.steps] == [0, 1, 0]


def test_with_less_motion_all_are_there_at_once(stillness: None) -> None:
    made = stops()
    made.set_stops([replace(step, filling="full") for step in STEPS])
    assert [row.ring.at for row in made.steps] == [1, 1, 1]


def test_a_first_look_shows_how_things_stand_without_a_show() -> None:
    made = stops("full")
    assert [row.ring.at for row in made.steps] == [1, 1, 1]
    assert not any(row.ring.moving for row in made.steps)


def test_another_suggestion_has_its_own_rings() -> None:
    made = stops("full")
    old = list(made.steps)
    made.set_stops([Stop("new", "Close five tabs", "Chrome")])
    assert not any(row.isVisible() for row in old), "at once, or they would lie under the new one"
    pump()
    assert [row.stop.id for row in made.steps] == ["new"] and made.steps[0].ring.at == 0
    assert not any(shiboken6.isValid(row) for row in old)
    made.set_stops([])
    assert not made.isVisible(), "nothing to change takes no room"


def test_a_step_under_way_does_not_blink() -> None:
    made = stops("half")
    pump(10)
    with counted() as count:
        pump(30)
    assert made.isVisible() and (count.paints, count.timers) == (0, 0)


def ring(filling: str) -> QImage:
    """The second one of three, so that the thread comes from above and goes on below."""

    return picture(stops(filling).steps[1]).copy(0, 14, 9, 9)


def test_a_ring_shows_how_far_its_change_is() -> None:
    """Open, half and full can be told apart without colour, and no thread shines through."""

    rings = {filling: ring(filling) for filling in ("open", "half", "full")}
    ink = {
        filling: sum(
            1 - image.pixelColor(x, y).lightnessF() / DAY.paper.lightnessF() for x in range(9) for y in range(9)
        ) / (1 - DAY.ink.lightnessF() / DAY.paper.lightnessF())
        for filling, image in rings.items()
    }
    assert ink == pytest.approx({"open": 37, "half": 50, "full": 64}, abs=3), "in pixels"
    assert {rings["open"].pixelColor(4, y).rgb() for y in range(2, 7)} == {DAY.paper.rgb()}
    assert rings["half"].pixelColor(4, 4) == rings["full"].pixelColor(4, 4) == DAY.ink


def test_a_change_that_did_not_work_does_not_look_like_one_that_has_not_begun() -> None:
    """There is a stroke through its ring. Where nobody can tell, the ring is broken in four.
    Both are quieter than what has happened."""

    def drawn(filling: str) -> list[list[float]]:
        """How much of the quieter ink there is, row by row. 1: all of it, and no more."""

        paper, image = DAY.paper.lightnessF(), ring(filling)
        return [
            [(paper - image.pixelColor(x, y).lightnessF()) / (paper - DAY.ink_2.lightnessF()) for x in range(9)]
            for y in range(9)
        ]

    failed, unsure = drawn("failed"), drawn("unsure")
    for rows in (failed, unsure):
        assert max(max(row) for row in rows) == pytest.approx(1, abs=0.05)
    assert min(failed[8 - at][at] for at in range(1, 8)) > 0.8, "from below on the left to above"
    assert max(failed[at][at] for at in (3, 5)) < 0.3, "and not the other way"
    assert max(unsure[y][x] for y in (1, 7) for x in (1, 7)) < 0.3 < 0.8 < min(
        unsure[0][4], unsure[8][4], unsure[4][0], unsure[4][8]
    ), "the thread meets it above and below"
    assert max(unsure[y][x] for y in range(2, 7) for x in range(2, 7)) < 0.3, "and there is nothing in it"


def test_a_change_that_fails_on_the_way_empties_as_any_other() -> None:
    made = stops("half")
    made.set_stops([replace(step, filling="failed") for step in STEPS])
    for first, second, third in watch(made):
        assert second == 0.45 or third == 0, "the last one first"
        assert first == 0.45 or second == 0
    assert [row.ring.at for row in made.steps] == [0, 0, 0]


def test_the_words_carry_the_state() -> None:
    made = Stops("What it changes")
    made.set_stops([replace(STEPS[0], filling="full", spoken="done"), STEPS[2]])
    shown(made)
    assert [spoken(row) for row in made.steps] == [
        "Open str.split in the Python docs, docs.python.org, done", "Go to the tests",
    ]
    assert role(made.steps[0]) is QAccessible.Role.StaticText


def test_a_step_says_what_changes_and_where() -> None:
    made = stops()
    window = made.window()
    assert [one.words for one in read(window)] == [
        "Open str.split in the Python docs", "docs.python.org", "Show parser.py, line 88", "VS Code",
        "Go to the tests",
    ]
    assert_readable(window)
    made.set_stops([Stop("a", "HHH", "HHH")])
    pump()
    first, where = read(window)
    assert where.box.right() >= made.width() - 2 and first.box.left() <= 24, "each at its edge"
    assert where.box.bottom() == first.box.bottom(), "on one line"


def test_a_step_that_changes_is_read_out_anew_and_takes_the_room_it_needs() -> None:
    made = stops()
    window, high = made.window(), made.height()
    long = "a-very-long-subdomain.documentation.example.org"
    made.set_stops([replace(STEPS[0], where=long, spoken="done"), *STEPS[1:]])
    assert spoken(made.steps[0]) == f"Open str.split in the Python docs, {long}, done"
    pump()
    assert made.height() == high + 17, "one line more, for the address"
    assert_nothing_clipped(window)


def test_a_long_address_is_shown_whole_under_the_text() -> None:
    long = "a-very-long-subdomain.documentation.example.org"
    made = Stops("What it changes")
    made.set_stops([Stop("a", "Open the documentation of every string method there is", long), STEPS[1]])
    window = shown(made, width=380)
    row, short = made.steps
    assert not row._beside(row.width()) and short._beside(short.width())
    assert_nothing_clipped(window)
    assert [one.words for one in read(window)][1] == long and not row.toolTip()
    assert row.height() == 2 * 8 + 2 * 21 + 17, "two lines, and one for the address"


def test_of_an_address_that_is_too_long_the_end_is_kept() -> None:
    """The end says whose it is."""

    seen = []
    for beginning in ("one", "another"):
        made = Stops("What it changes")
        made.set_stops([Stop("a", "Open the page", f"{beginning}.{'very-' * 20}long.example.org")])
        shown(made, width=300)
        seen.append(picture(made.steps[0]))
        [shown_there] = [one.words for one in read(made.window()) if "example" in one.words]
        assert shown_there.startswith("…") and shown_there.endswith("long.example.org")
        assert plain(made.steps[0].toolTip()).startswith(f"{beginning}.very-")
    assert seen[0] == seen[1], "what differs is not shown"


def test_the_line_connects_the_stops_and_ends_with_them() -> None:
    made = stops()
    image = picture(made)
    box = inked(image.copy(0, 0, 9, image.height()))
    first, last = made.steps[0], made.steps[-1]
    assert (box.top(), box.bottom()) == (first.y() + 14, last.y() + 22)
    assert image.pixelColor(4, first.y() + first.height()) == DAY.ink


# -- breath -----------------------------------------------------------------

BOX = [Phase("up", 4), Phase("level", 4), Phase("down", 4), Phase("level", 4)]
SLOW = [Phase("up", 4), Phase("level", 7), Phase("down", 8)]


def test_a_breath_begins_at_the_bottom_and_ends_there() -> None:
    assert moment(BOX, 0) == Moment(0, 0.0, 0.0, 4)
    assert moment(BOX, 6).level == 1.0 and moment(BOX, 6).phase == 1
    assert moment(BOX, 14).level == 0.0 and moment(BOX, 14).phase == 3
    assert moment(BOX, 16) == moment(BOX, 0), "breath follows breath"


@pytest.mark.parametrize("cycle", [BOX, SLOW], ids=["box", "slow"])
def test_the_line_never_jumps(cycle: list[Phase]) -> None:
    whole = sum(phase.seconds for phase in cycle)
    levels = [moment(cycle, step / 50).level for step in range(int(whole * 100))]
    assert max(abs(there - here) for here, there in zip(levels, levels[1:], strict=False)) < 0.02
    assert min(levels) == 0 and max(levels) == 1


def test_only_the_dot_is_drawn_again() -> None:
    breath = Breath(SLOW, "One breath")
    shown(breath, width=720, height=300)
    assert role(breath) is QAccessible.Role.Graphic and spoken(breath) == "One breath"
    breath.go_to(2.0)
    pump()
    line, painted, left = breath._line.picture().cacheKey(), Painted(breath), breath._around(breath._moment)
    breath.go_to(2.1)
    pump()
    assert painted.boxes and all(box.width() <= 40 and box.height() <= 40 for box in painted.boxes)
    for place in (left, breath._around(breath._moment)):
        assert any(box.contains(place) for box in painted.boxes), "where it was and where it is"
    assert breath._line.picture().cacheKey() == line, "the line is only copied"
    seen = pixels(picture(breath), DAY.mark)
    around = breath._around(breath._moment)
    assert seen and all(around.contains(point) for point in seen)


def test_it_tells_which_phase_begins_and_stops_when_told() -> None:
    breath = Breath([Phase("up", 0.05), Phase("down", 0.05)], "One breath")
    heard: list[int] = []
    breath.entered.connect(lambda phase: heard.append(phase))
    shown(breath, height=200)
    breath.start()
    until(lambda: len(heard) >= 3)
    assert heard[:3] == [0, 1, 0]
    breath.stop()
    assert not breath.running
    pump(5)
    with counted() as count:
        pump(30)
    assert (count.paints, count.timers) == (0, 0)


def test_a_breath_nobody_sees_costs_nothing_and_goes_on_by_the_clock() -> None:
    breath = Breath(SLOW, "One breath")
    window = shown(breath, height=200)
    breath.start()
    window.hide()
    pump(5)
    with counted() as count:
        pump(30)
    assert count.timers == 0 and not breath.running
    breath._began -= 5  # five seconds behind closed curtains
    window.show()
    assert breath.running and breath._moment.phase == 1
    window.hide()
    breath.stop()
    window.show()
    assert not breath.running, "what was stopped does not begin by itself"


def test_a_breath_that_was_hidden_twice_goes_on() -> None:
    """A window can be put into the Dock and closed from there."""

    breath = Breath(SLOW, "One breath")
    window = shown(breath, height=200)
    breath.start()
    window.showMinimized()
    window.hide()
    pump()
    assert not breath.running
    window.showNormal()
    pump()
    assert breath.isVisible() and breath.running


def test_the_line_changes_with_the_day() -> None:
    breath = Breath(SLOW, "One breath")
    shown(breath, height=300)
    breath.go_to(6)
    for kind, palette in (("day", DAY), ("night", NIGHT), ("day", DAY)):
        theme().show(kind)  # type: ignore[arg-type]
        image, top = picture(breath), int(breath._y(1.0))
        assert image.pixelColor(breath.width() * 9 // 19, top) == palette.ink
        assert image.pixelColor(20, breath.height() - 17) == palette.lane


def test_with_less_motion_the_dot_waits_where_the_phase_ends(stillness: None) -> None:
    breath = Breath(SLOW, "One breath")
    shown(breath, width=400, height=200)
    breath.start()
    assert breath._timer.interval() > 3000, "one step for each phase, not sixty in a second"
    first = breath._point(breath._moment)
    breath.go_to(1.0)
    assert breath._point(breath._moment) == first
    assert first.y() == pytest.approx(breath._y(1.0))
    breath.go_to(4.5)
    assert breath._point(breath._moment) != first
    for seconds, level in ((4.5, 1.0), (13.0, 0.0)):
        breath.go_to(seconds)
        assert breath._point(breath._moment).y() == pytest.approx(breath._y(level))
    breath.stop()
