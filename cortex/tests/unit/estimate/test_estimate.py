"""The whole estimate, told and asked as the daemon does it."""

from __future__ import annotations

import gc
import random
import sys
from collections.abc import Callable
from functools import partial
from types import FrameType
from zoneinfo import ZoneInfo

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.leetcode import LeetCodeContext, SubmissionResult
from cortex.services.estimate import (
    Away,
    Estimate,
    FailedAttempts,
    Five,
    Hard,
    Now,
    Piece,
    Said,
    SameError,
    Usual,
)
from cortex.services.estimate.fronts import Role
from cortex.services.noticing.look import Look
from cortex.services.noticing.rules import HardProblem
from cortex.tests.unit.estimate.kept import NINE, Desk, digest

MINUTE = 60_000
FIVE = 5 * MINUTE
HOUR = 60 * MINUTE
EVER = 0, 1 << 60


NOTHING = Now(None, "nobody there", None, False, None)


# -- focus ----------------------------------------------------------------------------


def test_after_ten_minutes_with_one_thing_it_is_deep() -> None:
    desk = Desk()
    desk.at("parser", 590)
    now = desk.estimate.now()
    assert now.piece == Piece(NINE, NINE + 590_000, 590) and not now.deep
    desk.work(10)
    now = desk.estimate.now()
    assert now.deep and now.undivided == 1.0 and now.unknown is None
    desk.at("docs", 300, "help")
    desk.at("terminal", 300, "tool")
    assert desk.estimate.now().deep


def test_it_is_not_deep_while_they_look_elsewhere_and_is_again_when_they_are_back() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at("mail", 50, "aside")
    now = desk.estimate.now()
    assert not now.deep and now.piece == Piece(NINE, NINE + 1_200_000, 1200)
    desk.at("parser", 10)
    assert desk.estimate.now().deep
    desk.at("mail", 70, "aside")
    assert desk.estimate.now().piece == Piece(NINE + 1_260_000, NINE + 1_330_000, 70)


def test_a_minute_beside_the_screen_ends_a_piece_and_half_of_that_does_not() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at(None, 30, "away")
    now = desk.estimate.now()
    assert not now.deep and now.piece == Piece(NINE, NINE + 1_200_000, 1200)
    assert now.undivided is not None and 0.5 < now.undivided < 0.7
    desk.at("parser", 10)
    assert desk.estimate.now().deep
    desk.at(None, 180, "away")
    now = desk.estimate.now()
    assert now.undivided is None and now.unknown == "too little seen" and now.piece is None
    desk.at("parser", 70)  # a minute could be a look, here as everywhere
    assert desk.estimate.now().piece == Piece(NINE + 1_420_000, NINE + 1_490_000, 70)


def test_nobody_is_deep_whom_nobody_knows_to_be_there() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.pass_by(119)
    assert desk.estimate.now().deep
    desk.pass_by(1)
    now = desk.estimate.now()
    assert not now.deep and now.undivided is None and now.unknown == "nobody there"
    assert now.piece == Piece(NINE, NINE + 1_200_000, 1200)
    desk.estimate.here()
    assert desk.estimate.now().deep
    desk.estimate.gone()
    assert not desk.estimate.now().deep


def test_whoever_reads_may_be_still_for_five_minutes() -> None:
    desk = Desk()
    desk.at("paper", 300, reading=True)
    for _ in range(4):
        desk.pass_by(299)
        assert desk.estimate.now().deep == (desk.wall_ms >= NINE + 600_000)
        desk.estimate.here()
    assert desk.estimate.now().piece == Piece(NINE, desk.wall_ms, 300 + 4 * 299)
    desk.pass_by(300)
    now = desk.estimate.now()
    assert now[:4] == (None, "nobody there", None, False)


def test_whatever_is_not_said_to_be_read_is_not() -> None:
    desk = Desk()
    desk.estimate.turn("parser")
    desk.estimate.here()
    desk.pass_by(119)
    assert desk.estimate.now().unknown == "too little seen"
    desk.pass_by(1)
    assert desk.estimate.now().unknown == "nobody there"


def test_what_is_known_counts_and_not_how_long_ago_it_began() -> None:
    desk = Desk()
    desk.at("paper", 400)
    desk.pass_by(280)
    desk.at("paper", 190)
    now = desk.estimate.now()
    assert now.piece == Piece(NINE, NINE + 870_000, 590) and not now.deep
    desk.work(10)
    assert desk.estimate.now().deep


def test_sleep_is_never_counted_although_nobody_says_so() -> None:
    desk = Desk()
    desk.at("parser", 300)
    desk.clock.sleep(100_000)
    desk.estimate.here()
    desk.work(100)
    assert desk.estimate.now().piece == Piece(NINE, NINE + 500_000, 400)


class OneAfterTheOther(FakeClock):
    """A busy Mac takes its time between the reading of one clock and that of the next."""

    def monotonic_ns(self) -> int:
        return super().monotonic_ns() + self.wall_unix_ms * 7919 % 500_000_000


def test_two_clocks_that_are_read_one_after_the_other_are_no_sleep() -> None:
    desk = Desk()
    desk.clock = OneAfterTheOther(wall_unix_ms=NINE, mono_ns=5_000_000_000_000)
    desk.estimate = Estimate(desk.rows, desk.clock, digest)
    desk.at("parser", 1000)
    assert desk.estimate.now().piece == Piece(NINE, NINE + 1_000_000, 1000)


# -- why nobody can tell --------------------------------------------------------------


def test_why_it_cannot_be_told() -> None:
    desk = Desk()
    assert desk.estimate.now()[:2] == (None, "nobody there")
    desk.estimate.here()
    assert desk.estimate.now()[:2] == (None, "not told")
    desk.at("parser", 170)
    assert desk.estimate.now()[:2] == (None, "too little seen")
    desk.work(10)
    assert desk.estimate.now()[:2] == (1.0, None)
    desk.estimate.gone()
    assert desk.estimate.now()[:2] == (None, "nobody there")
    desk.estimate.here()
    assert desk.estimate.now()[:2] == (1.0, None)


@pytest.mark.parametrize("why", ["on a call", "paused"])
def test_a_call_and_a_pause_go_on_until_somebody_says_that_they_are_over(why: Away) -> None:
    desk = Desk()
    desk.at("parser", 700)
    desk.estimate.gone(why)
    # Whatever comes to the front meanwhile, whoever touches it, and if the screen is locked.
    desk.at("mail", 200, "aside")
    desk.estimate.gone()
    desk.at("parser", 50)
    now = desk.estimate.now()
    assert now[:2] == (None, why) and not now.deep
    assert now.piece == Piece(NINE, NINE + 700_000, 700)
    desk.estimate.back()
    assert desk.estimate.now()[:2] == (None, "nobody there")
    desk.at("parser", 10)
    assert desk.estimate.now().deep
    assert desk.estimate.day(*EVER).pieces == ()
    # And after more than five minutes it was a break.
    desk.estimate.gone(why)
    desk.work(300)
    desk.estimate.back()
    desk.at("parser", 100)
    assert desk.estimate.now().piece == Piece(desk.wall_ms - 100_000, desk.wall_ms, 100)


def test_after_a_pause_nobody_knows_what_is_in_front_until_it_is_told() -> None:
    desk = Desk()
    desk.at("parser", 700)
    for why, known in (("on a call", 710), ("paused", 710)):
        desk.estimate.gone(why)
        desk.pass_by(60)
        desk.estimate.back()
        desk.work(20)
        assert desk.estimate.now().unknown == ("not told" if why == "paused" else None)
        piece = desk.estimate.now().piece
        assert piece is not None and piece.seconds == known


def test_a_browser_that_does_not_say_what_it_shows_is_something_else() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.turn(None)
    desk.work(60)
    now = desk.estimate.now()
    # Four minutes of the last five are known, and a minute elsewhere is a look.
    assert now[:2] == (1.0, None) and not now.deep
    assert now.piece == Piece(NINE, NINE + 1_200_000, 1200)
    desk.work(70)
    now = desk.estimate.now()
    assert now[:3] == (None, "not told", None) and not now.deep
    desk.at("parser", 100)
    assert desk.estimate.now().piece == Piece(NINE + 1_330_000, NINE + 1_430_000, 100)
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 1_200_000, 1200),)


def test_nobody_is_told_that_it_was_one_thing_who_was_mostly_elsewhere() -> None:
    """In turn a minute of work, and nearly five in a browser that does not say what it shows."""

    desk = Desk()
    for _ in range(30):
        desk.at("parser", 60)
        desk.estimate.turn(None)
        desk.work(290)
        assert desk.estimate.now().piece is None and not desk.estimate.now().deep
    assert desk.estimate.day(*EVER) == ((), (), ())


def test_whoever_locks_the_screen_is_not_there_whatever_is_in_front() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.estimate.turn(None)
    desk.estimate.here()
    desk.estimate.gone()
    assert desk.estimate.now().unknown == "nobody there"
    desk.pass_by(3600)
    assert desk.estimate.now().unknown == "nobody there"


# -- looks elsewhere ------------------------------------------------------------------


@pytest.mark.parametrize("role", ["work", "aside", "help"])
def test_a_glance_at_something_else_ends_nothing(role: Role) -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at("terminal", 300, "tool")
    desk.estimate.turn("board", role)
    desk.pass_by(3)
    desk.at("terminal", 70, "tool")
    now = desk.estimate.now()
    assert now.piece == Piece(NINE, NINE + 1_573_000, 1573) and now.deep
    assert now.undivided is not None and now.undivided > 0.8


def test_whoever_moves_on_to_other_work_takes_the_terminal_along() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at("letter", 70)
    desk.at("terminal", 530, "tool")
    now = desk.estimate.now()
    assert now.piece == Piece(NINE + 1_200_000, NINE + 1_800_000, 600) and now.deep


@pytest.mark.parametrize("notes", ["help", "work"])
def test_a_paper_with_notes_beside_it_is_one_thing_whatever_the_notes_are_written_in(
    notes: Role,
) -> None:
    desk = Desk()
    for _ in range(40):
        desk.at("paper", 60, "help", reading=True)
        desk.at("notes", 30, notes)
    now = desk.estimate.now()
    assert now.undivided == 1.0 and now.deep and now.piece == Piece(NINE, desk.wall_ms, 3600)


# -- rows -----------------------------------------------------------------------------


def open_pieces(desk: Desk) -> list[tuple]:
    return [row[:4] for row in desk.rows.still[0]]


def test_every_five_minutes_by_the_clock_have_a_row_if_they_are_known() -> None:
    desk = Desk(NINE + 2 * MINUTE)
    desk.at("parser", 300)
    assert desk.rows.by_five == {NINE: (100, False)}
    desk.at("mail", 300, "aside")
    assert desk.rows.by_five.keys() == {NINE, NINE + FIVE}
    # Gone with ten seconds left of the next five, and again after ten seconds of others.
    desk.work(170)
    desk.estimate.gone()
    desk.pass_by(610)
    desk.at("parser", 10)
    assert desk.rows.by_five.keys() == {NINE, NINE + FIVE, NINE + 2 * FIVE}


def test_five_minutes_have_a_row_once_it_shows_that_somebody_was_there() -> None:
    desk = Desk()
    desk.at("paper", 250, reading=True)
    desk.pass_by(200)
    desk.estimate.now()
    assert desk.rows.by_five == {}
    desk.estimate.here()
    assert desk.rows.by_five == {NINE: (100, False)}
    # They leave, and the page stays in front of an empty chair.
    for _ in range(40):
        desk.pass_by(10)
        desk.estimate.now()
    assert desk.rows.by_five == {NINE: (100, False)}


def test_a_window_that_comes_to_the_front_by_itself_is_nobody() -> None:
    reading = Desk()
    reading.at("paper", 250, "help", reading=True)
    reading.pass_by(290)
    reading.estimate.turn("a dialog", reading=True)
    writing = Desk()
    writing.at("parser", 900)
    writing.pass_by(115)
    writing.estimate.turn("a dialog")
    for desk in (reading, writing):
        assert desk.estimate.now().unknown is None
        desk.pass_by(600)
        assert desk.estimate.now().piece is None
    # Only what somebody has vouched for with a touch before.
    assert reading.rows.by_five == {NINE: (100, False)}
    assert writing.rows.rows == [(NINE, NINE + 900_000, 900, "#parser")]


def test_if_somebody_was_there_all_the_time_all_of_it_counts() -> None:
    desk = Desk()
    desk.at("paper", 250, reading=True)
    desk.pass_by(250)
    desk.estimate.turn("a dialog", reading=True)
    desk.pass_by(20)
    desk.estimate.here()
    assert desk.rows.by_five.keys() == {NINE}
    desk.work(80)
    assert desk.rows.by_five.keys() == {NINE, NINE + FIVE}
    assert desk.estimate.now().piece == Piece(NINE + 500_000, NINE + 600_000, 100)


def test_five_minutes_know_whether_they_were_an_aside() -> None:
    desk = Desk()
    desk.at("parser", 300)
    desk.at("film", 300, "aside", reading=True)
    assert desk.rows.by_five == {NINE: (100, False), NINE + FIVE: (100, True)}
    assert desk.estimate.day(*EVER).fives == (Five(NINE, 1.0), Five(NINE + FIVE, 1.0, True))


def test_a_film_is_known_as_one_however_rarely_they_touch_the_mac() -> None:
    """Of how undivided that was nobody can tell, and nobody asks. A browser that does not say what
    is in it may show anything."""

    desk = Desk()
    desk.estimate.turn("film", "aside", reading=True)
    desk.work(20)
    desk.pass_by(400)
    desk.work(20)
    assert desk.rows.by_five == {NINE: (1, True)}
    desk.estimate.turn(None, reading=True)
    desk.work(600)
    assert [at for at, (_, aside) in desk.rows.by_five.items() if aside] == [NINE]


def test_a_piece_of_a_quarter_of_an_hour_is_kept_and_a_shorter_one_is_not() -> None:
    desk = Desk()
    desk.at("parser", 890)
    desk.at("mail", 900, "aside")
    desk.at("letter", 700)
    assert desk.rows.rows == [(NINE + 890_000, NINE + 1_790_000, 900, "#mail")]


def test_a_piece_ends_when_they_leave() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    desk.at("mail", 30, "aside")
    desk.pass_by(299)
    desk.estimate.now()
    assert desk.rows.rows == []
    desk.pass_by(1)
    assert desk.estimate.now().piece is None
    assert desk.rows.rows == [(NINE, NINE + 1_000_000, 1000, "#parser")]
    assert desk.rows.still == ([], [])


def test_a_short_piece_leaves_no_row_when_they_leave() -> None:
    desk = Desk()
    desk.at("parser", 600)
    assert open_pieces(desk) == [(NINE, NINE + 600_000, 600, "#parser")]
    desk.pass_by(300)
    desk.estimate.now()
    assert desk.rows.still == ([], []) and desk.rows.rows == []


def test_it_is_written_that_a_piece_is_open_even_if_little_is_known_yet() -> None:
    desk = Desk(NINE + 4 * MINUTE)
    desk.at("parser", 60)
    assert desk.rows.by_five == {}
    assert open_pieces(desk) == [(NINE + 240_000, NINE + 300_000, 60, "#parser")]


def test_a_night_is_not_written_down_in_five_minutes_each() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    writes = desk.rows.writes
    desk.pass_by(10 * 3600)
    desk.estimate.here()
    assert desk.rows.writes <= writes + 2


def test_what_is_open_is_written_every_five_minutes_and_replaced() -> None:
    desk = Desk()
    desk.at("parser", 900)
    assert open_pieces(desk) == [(NINE, NINE + 900_000, 900, "#parser")]
    desk.work(300)
    assert open_pieces(desk) == [(NINE, NINE + 1_200_000, 1200, "#parser")]
    assert desk.rows.rows == []
    # Whoever asks is told of it once, and as far as it has come.
    desk.work(50)
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 1_250_000, 1250),)


def test_nothing_is_written_while_nobody_is_there() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    desk.pass_by(400)
    desk.estimate.now()
    writes = desk.rows.writes
    for _ in range(100):
        desk.pass_by(300)
        desk.estimate.turn(f"slide {desk.seconds}", "work")
    assert desk.rows.writes == writes


# -- an end and a beginning -----------------------------------------------------------


async def again(desk: Desk) -> Desk:
    """The process has ended, by itself or not, and another one takes up what is on the disk."""

    other = Desk(rows=desk.rows)
    other.clock = desk.clock
    other.estimate = Estimate(other.rows, other.clock, digest)
    await other.estimate.load()
    return other


@pytest.mark.parametrize("gone", [10, 60, 120, 180, 240, 290])
async def test_whoever_comes_back_within_five_minutes_goes_on_whenever_it_was_killed(
    gone: int,
) -> None:
    for worked in range(1500, 1800, 10):
        desk = Desk()
        desk.at("parser", worked)
        desk.pass_by(gone)
        desk = await again(desk)
        desk.at("parser", 30)
        # What it had seen since the last row is lost, and counts as not known.
        assert desk.estimate.now().piece == Piece(NINE, desk.wall_ms, 1530)


async def test_after_a_kill_nobody_knows_better_than_to_ten_minutes() -> None:
    for gone, goes_on in ((599, True), (600, False)):
        desk = Desk()
        desk.at("parser", 1500)
        desk.pass_by(gone)
        desk = await again(desk)
        assert (desk.estimate.now().piece is not None) is goes_on
        assert len(desk.rows.rows) == (not goes_on)


async def test_whoever_had_left_before_it_was_killed_has_left() -> None:
    desk = Desk()
    desk.at("parser", 1450)
    desk.pass_by(200)
    desk.estimate.now()
    assert open_pieces(desk) == [(NINE, NINE + 1_450_000, 1450, "#parser")]
    desk.pass_by(400)
    desk = await again(desk)
    assert desk.estimate.now().piece is None


async def test_after_a_new_start_the_terminal_belongs_to_the_same_work_as_before() -> None:
    """Also if there was mail in between when it ended, or a page of which nobody can tell."""

    for between in ("mail", None):
        pieces = []
        for ends in (False, True):
            desk = Desk()
            desk.at("parser", 1200)
            desk.estimate.turn(between, "aside")
            desk.work(200)
            if ends:
                await desk.estimate.close()
                desk = await again(desk)
            desk.estimate.turn(between, "aside")
            desk.work(100)
            desk.at("terminal", 100, "tool")
            assert desk.rows.still[0][-1][5] == "#parser"
            desk.at("parser", 1100)
            pieces.append(desk.estimate.day(*EVER).pieces)
        assert pieces[0] == pieces[1]
        assert pieces[0][-1] == Piece(NINE + 1_500_000, NINE + 2_700_000, 1200)


@pytest.mark.parametrize("role", ["aside", "help"])
async def test_after_a_new_start_nothing_but_work_has_tools(role: Role) -> None:
    """Also not a page that has stood for the work until then."""

    desk = Desk()
    desk.at("this", 500, role)
    await desk.estimate.close()
    desk = await again(desk)
    desk.at("terminal", 100, "tool")
    assert desk.estimate.now().piece == Piece(NINE + 500_000, NINE + 600_000, 100)


async def test_a_piece_goes_on_after_a_new_start() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    await desk.estimate.close()
    desk.pass_by(200)
    desk = await again(desk)
    now = desk.estimate.now()
    assert now.piece == Piece(NINE, NINE + 1_000_000, 1000) and not now.deep
    desk.at("parser", 10)
    now = desk.estimate.now()
    assert now.piece == Piece(NINE, NINE + 1_210_000, 1010) and now.deep


async def test_the_tool_in_front_after_a_new_start_still_belongs_to_the_work() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    desk.at("terminal", 200, "tool")
    desk = await again(desk)
    desk.at("terminal", 100, "tool")
    piece = desk.estimate.now().piece
    assert piece is not None and piece.start_ms == NINE


async def test_of_two_that_were_open_only_the_last_goes_on() -> None:
    desk = Desk()
    desk.at("parser", 1130)
    desk.at("mail", 70, "aside")
    assert [row[3] for row in desk.rows.still[0]] == ["#parser", "#mail"]
    desk = await again(desk)
    assert desk.rows.rows == [(NINE, NINE + 1_130_000, 1130, "#parser")]
    assert open_pieces(desk) == [(NINE + 1_130_000, NINE + 1_200_000, 70, "#mail")]
    desk.at("mail", 100, "aside")
    assert desk.estimate.now().piece == Piece(NINE + 1_130_000, NINE + 1_300_000, 170)


async def test_other_work_after_a_new_start_does_not_take_it_over() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    await desk.estimate.close()
    desk = await again(desk)
    desk.at("letter", 100)
    assert desk.estimate.now().piece == Piece(NINE + 1_000_000, NINE + 1_100_000, 100)
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 1_000_000, 1000),)


async def test_a_process_that_dies_loses_five_minutes_at_most() -> None:
    desk = Desk()
    desk.at("parser", 1190)
    # And another one that dies before anything new is written loses nothing.
    for _ in range(3):
        desk = await again(desk)
    desk.at("mail", 100, "aside")
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 900_000, 900),)


@pytest.mark.parametrize("wait", [300, 40_000])
async def test_after_five_minutes_it_is_over(wait: int) -> None:
    desk = Desk()
    desk.at("parser", 900)
    await desk.estimate.close()
    desk.pass_by(wait)
    desk = await again(desk)
    assert desk.estimate.now().piece is None
    assert desk.rows.rows == [(NINE, NINE + 900_000, 900, "#parser")]
    assert desk.rows.still == ([], [])


async def test_what_was_open_and_short_is_not_there_any_more() -> None:
    desk = Desk()
    desk.at("parser", 600)
    assert desk.rows.still != ([], [])
    desk.pass_by(1000)
    desk = await again(desk)
    assert desk.rows.still == ([], []) and desk.rows.rows == []


async def test_at_the_end_everything_is_written_down_that_somebody_saw() -> None:
    desk = Desk()
    desk.at("paper", 1190, reading=True)
    desk.pass_by(200)
    assert desk.estimate.now().piece == Piece(NINE, NINE + 1_390_000, 1390)
    await desk.estimate.close()
    assert open_pieces(desk) == [(NINE, NINE + 1_190_000, 1190, "#paper")]
    assert desk.rows.by_five.keys() == {NINE + place * FIVE for place in range(4)}


async def test_after_a_new_start_it_is_over_if_they_do_not_come_back() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    await desk.estimate.close()
    desk.pass_by(200)
    desk = await again(desk)
    desk.pass_by(99)
    assert desk.estimate.now().piece is not None
    desk.pass_by(1)
    assert desk.estimate.now().piece is None
    assert desk.rows.rows == [(NINE, NINE + 1_000_000, 1000, "#parser")]


async def test_a_clock_that_was_set_back_in_between_ends_it_too() -> None:
    desk = Desk()
    desk.at("parser", 1000)
    await desk.estimate.close()
    desk.clock.jump_wall(-HOUR)
    desk = await again(desk)
    desk.at("parser", 100)
    assert desk.estimate.now().piece == Piece(desk.wall_ms - 100_000, desk.wall_ms, 100)
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 1_000_000, 1000),)


@pytest.mark.parametrize(("thing", "seconds"), [("parser", 600), (None, 1000)])
async def test_and_what_was_short_or_had_no_name_leaves_nothing_then(
    thing: str | None, seconds: int
) -> None:
    desk = Desk()
    desk.estimate.turn(thing)
    desk.estimate.here()
    desk.work(seconds)
    await desk.estimate.close()
    assert desk.rows.still != ([], [])
    desk.clock.jump_wall(-HOUR)
    desk = await again(desk)
    assert desk.rows.still == ([], []) and desk.rows.rows == []


async def test_after_a_new_start_nobody_knows_whose_a_browser_was_that_says_nothing() -> None:
    desk = Desk()
    desk.at("mail", 1000, "aside")
    await desk.estimate.close()
    desk = await again(desk)
    desk.estimate.turn(None)
    desk.estimate.here()
    desk.work(70)
    desk.at("parser", 100)
    assert desk.estimate.now().piece == Piece(NINE + 1_070_000, NINE + 1_170_000, 100)


async def test_what_was_hard_going_when_it_ended_is_told_afterwards() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    await desk.estimate.close()
    desk = await again(desk)
    [hard] = desk.estimate.day(*EVER).hard
    assert hard == Hard(NINE + 200_000, NINE + 1_200_000, SameError(16))


# -- clocks that are set --------------------------------------------------------------


@pytest.mark.parametrize("hours", [-5, -1, 1, 7])
def test_a_clock_that_is_set_makes_no_hour_that_never_was(hours: int) -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.clock.jump_wall(hours * HOUR)
    desk.work(1200)
    desk.at("mail", 300, "aside")
    # Twenty minutes on each side, and five of mail.
    assert len(desk.rows.by_five) == 9
    now = NINE + 2_700_000 + hours * HOUR
    assert desk.estimate.day(*EVER).pieces == (Piece(now - 2_700_000, now - 300_000, 2400),)


def test_the_same_five_minutes_twice_have_one_row() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.clock.jump_wall(-10 * MINUTE)
    desk.at("mail", 150, "aside")
    desk.at("parser", 450)
    assert desk.rows.by_five.keys() == {NINE, NINE + FIVE}
    assert desk.rows.by_five[NINE][0] < 100


# -- hard going -----------------------------------------------------------------------


def test_a_sign_is_hard_for_two_minutes_after_the_look_that_saw_it() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.estimate.struggling("E1", desk.seconds - 500, SameError(8))
    desk.work(120)
    now = desk.estimate.now()
    assert now.hard and now.why == SameError(8)
    desk.work(1, every=1)
    assert not desk.estimate.now().hard and desk.estimate.now().why is None


def test_five_minutes_that_are_over_do_not_end_it() -> None:
    desk = Desk()
    desk.at("parser", 590)
    desk.estimate.struggling("E1", desk.seconds - 500, SameError(8))
    desk.work(20)
    assert desk.estimate.now().why == SameError(8)


def test_something_can_be_hard_going_although_nobody_has_touched_anything_yet() -> None:
    desk = Desk()
    desk.estimate.struggling("problem 7", desk.seconds - 60, FailedAttempts(3))
    assert desk.estimate.now().why == FailedAttempts(3)
    # But only from now on: nobody has seen them before. So there is no stretch to tell of yet.
    assert desk.estimate.day(*EVER).hard == ()
    desk.estimate.here()
    desk.work(10)
    desk.estimate.struggling("problem 7", desk.seconds - 70, FailedAttempts(3))
    hard = Hard(NINE, NINE + 10_000, FailedAttempts(3))
    assert desk.estimate.day(*EVER).hard == (hard,)
    desk.pass_by(700)
    assert desk.estimate.day(*EVER).hard == (hard,)


def test_the_sign_that_was_seen_last_says_why() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 700, SameError(11))
    desk.work(20)
    desk.estimate.struggling("problem 7", desk.seconds - 30, FailedAttempts(2))
    assert desk.estimate.now().why == SameError(11)
    desk.work(110)
    assert desk.estimate.now().why == FailedAttempts(2)
    # Of two that do not overlap the later one.
    desk.estimate.struggling("E2", desk.seconds - 50, SameError(8))
    desk.work(60)
    desk.estimate.struggling("problem 8", desk.seconds - 10, FailedAttempts(3))
    assert desk.estimate.now().why == FailedAttempts(3)


def look(desk: Desk, about: str, since: float, seconds: int, fact: Callable[[], object]) -> None:
    for _ in range(seconds // 10):
        desk.work(10)
        desk.estimate.struggling(about, since, fact())  # type: ignore[arg-type]


def test_a_stretch_ends_with_the_last_look_and_is_told_from_a_quarter_of_an_hour_on() -> None:
    desk = Desk()
    desk.at("parser", 600)
    since = desk.seconds
    look(desk, "E1", since, 890, lambda: SameError(int((desk.seconds - since) / 60)))
    assert desk.estimate.day(*EVER).hard == ()
    look(desk, "E1", since, 310, lambda: SameError(int((desk.seconds - since) / 60)))
    hard = Hard(NINE + 600_000, NINE + 1_800_000, SameError(20))
    assert desk.estimate.day(*EVER).hard == (hard,)
    assert desk.estimate.day(0, hard.start_ms).hard == desk.estimate.day(hard.end_ms, 1 << 60).hard == ()
    desk.work(900)
    assert desk.estimate.day(*EVER).hard == (hard,)
    assert desk.rows.hard_rows == [(*hard[:2], "same error", 20)]


def test_a_stretch_that_ends_because_they_leave_is_told_too() -> None:
    desk = Desk()
    desk.at("parser", 1190)
    desk.estimate.struggling("E1", desk.seconds - 960, SameError(16))
    desk.pass_by(300)
    assert desk.estimate.now().piece is None
    assert desk.estimate.day(*EVER).hard == (Hard(NINE + 230_000, NINE + 1_190_000, SameError(16)),)


def test_three_failed_attempts_are_told_and_two_are_not() -> None:
    for count in (2, 3):
        desk = Desk()
        desk.at("problem", 600)
        desk.estimate.struggling("problem 7", desk.seconds - 300, FailedAttempts(count))
        assert len(desk.estimate.day(*EVER).hard) == count - 2
        desk.work(900)
        assert len(desk.estimate.day(*EVER).hard) == count - 2
        desk.pass_by(1000)
        assert len(desk.estimate.day(*EVER).hard) == count - 2


def test_failed_attempts_are_the_same_once_they_are_a_row() -> None:
    desk = Desk()
    desk.at("problem", 600)
    desk.estimate.struggling("problem 7", desk.seconds - 300, FailedAttempts(4))
    hard = desk.estimate.day(*EVER).hard
    assert hard == (Hard(NINE + 300_000, NINE + 600_000, FailedAttempts(4)),)
    desk.pass_by(1000)
    assert desk.estimate.day(*EVER).hard == hard
    assert desk.rows.hard_rows == [(*hard[0][:2], "failed attempts", 4)]


def test_a_stretch_does_not_reach_over_a_break() -> None:
    """Whichever of the two is told first when they are back."""

    for first in ("here", "struggling"):
        desk = Desk()
        desk.at("parser", 1200)
        since = desk.seconds - 1000
        desk.estimate.struggling("E1", since, SameError(16))
        desk.pass_by(1000)
        if first == "here":
            desk.estimate.here()
        desk.estimate.struggling("E1", since, SameError(16))
        # In words of now it is all of it.
        assert desk.estimate.now().why == SameError(16)
        before = Hard(NINE + 200_000, NINE + 1_200_000, SameError(16))
        for seconds in range(10, 900, 10):
            look(desk, "E1", since, 10, partial(SameError, 16 + seconds // 60))
        assert desk.estimate.day(*EVER).hard == (before,)
        look(desk, "E1", since, 10, partial(SameError, 31))
        assert desk.estimate.day(*EVER).hard == (
            before, Hard(NINE + 2_200_000, NINE + 3_100_000, SameError(15)),
        )


def test_minutes_from_before_a_break_are_not_told_again_after_it() -> None:
    """Eighteen minutes with an error, ten for a coffee, and it is in sight for one more."""

    desk = Desk()
    desk.at("parser", 1200)
    since = desk.seconds - 1080
    desk.estimate.struggling("E1", since, SameError(18))
    desk.pass_by(600)
    desk.at("parser", 30)
    desk.estimate.struggling("E1", since, SameError(18))
    desk.work(30)
    desk.estimate.struggling("E1", since, SameError(19))
    desk.work(1200)
    assert desk.estimate.day(*EVER).hard == (
        Hard(NINE + 120_000, NINE + 1_200_000, SameError(18)),
    )


def test_the_same_problem_after_two_minutes_at_another_is_the_same_stretch() -> None:
    """The rule that sees it forgets the first when the second fails, and says that it begins anew."""

    desk, rule = Desk(), HardProblem()

    def at_problem(problem: str, failed: int, seconds: int) -> None:
        attempt = LeetCodeContext(
            problem_id=problem, wrong_answer_count=failed,
            last_submission_result=SubmissionResult.WRONG_ANSWER,
        )
        desk.estimate.turn("leetcode.com", reading=True)
        for _ in range(seconds // 10):
            desk.work(10)
            rule.see(Look(at=desk.seconds, working=True, present=True, attempt=attempt), 10.0)
            for hard in rule.hard:
                desk.estimate.struggling(hard.about, hard.since, FailedAttempts(hard.failed))

    at_problem("two sum", 1, 300)
    at_problem("two sum", 4, 1200)
    at_problem("three sum", 1, 120)
    at_problem("two sum", 4, 60)
    one = Hard(NINE + 10_000, NINE + 1_680_000, FailedAttempts(4))
    assert desk.estimate.day(*EVER).hard == (one,)
    desk.work(1200)
    assert desk.estimate.day(*EVER).hard == (one,)


def test_something_that_is_seen_again_after_five_minutes_is_another_stretch() -> None:
    """Also if nobody has asked for anything in between, and nothing was written down."""

    # The look that sees it again comes ten seconds later.
    for gap, one in ((280, True), (290, False), (400, False)):
        desk = Desk(NINE + 2 * MINUTE)
        desk.at("problem", 600)
        first = desk.seconds
        desk.estimate.struggling("two sum", first - 100, FailedAttempts(3))
        for _ in range(gap // 100):
            desk.pass_by(100)
            desk.estimate.here()
        desk.pass_by(gap % 100)
        look(desk, "two sum", desk.seconds, 20, partial(FailedAttempts, 4))
        hard = desk.estimate.day(*EVER).hard
        assert [found.fact for found in hard] == (
            [FailedAttempts(4)] if one else [FailedAttempts(3), FailedAttempts(4)]
        )
        assert hard[0].start_ms == NINE + 2 * MINUTE + 500_000


def test_it_is_not_written_down_at_every_look() -> None:
    desk = Desk()
    desk.at("parser", 10)
    since = desk.seconds
    look(desk, "E1", since, 1190, partial(SameError, 16))
    assert desk.rows.writes == 4 and len(desk.rows.still[1]) == 1


def test_it_is_written_down_although_nobody_was_seen() -> None:
    desk = Desk(NINE + 4 * MINUTE)
    for _ in range(6):
        desk.pass_by(10)
        desk.estimate.struggling("two sum", desk.seconds - 5, FailedAttempts(3))
    # As it stood when the five minutes were over, which was before the look that came then.
    assert desk.rows.still == ([], [(NINE + 250_000, NINE + 290_000, "failed attempts", 3, True)])


def test_what_is_seen_no_more_is_over_five_minutes_later() -> None:
    desk = Desk()
    desk.at("parser", 890)
    desk.estimate.struggling("E1", desk.seconds - 880, SameError(15))
    desk.work(300)
    # The five minutes at 9:15 found it still going on, and those at 9:20 do not.
    assert len(desk.rows.still[1]) == 1 and desk.rows.hard_rows == []
    desk.work(20)
    assert desk.rows.still[1] == [] and len(desk.rows.hard_rows) == 1


# -- what the person says -------------------------------------------------------------


def test_easy_wins_over_what_was_seen_until_they_take_it_back() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    [hard] = desk.estimate.day(*EVER).hard
    desk.estimate.said("easy", hard.start_ms, hard.end_ms)
    assert desk.estimate.day(*EVER).hard == () and not desk.estimate.now().hard
    desk.estimate.unsaid("easy", hard.start_ms, hard.end_ms)
    assert desk.estimate.day(*EVER).hard == (hard,) and desk.estimate.now().hard


def test_not_one_thing_takes_a_piece_away_until_they_take_it_back() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at("mail", 100, "aside")
    before = desk.estimate.day(*EVER)
    [piece] = before.pieces
    desk.estimate.said("not one thing", piece.start_ms, piece.end_ms)
    after = desk.estimate.day(*EVER)
    assert after.pieces == () and len(after.fives) == len(before.fives) - 4
    desk.estimate.unsaid("not one thing", piece.start_ms, piece.end_ms)
    assert desk.estimate.day(*EVER) == before


def test_nobody_is_told_that_it_is_one_thing_after_they_said_that_it_is_not() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    word = "not one thing", NINE, desk.wall_ms
    desk.estimate.said(*word)
    desk.work(1200)
    now = desk.estimate.now()
    assert now.piece is None and not now.deep and now.undivided == 1.0
    desk.at("letter", 600)
    assert desk.estimate.now().deep
    desk.at("parser", 600)
    desk.estimate.unsaid(*word)
    assert desk.estimate.day(*EVER).pieces == (Piece(NINE, NINE + 2_400_000, 2400),)


def test_what_they_call_hard_is_hard_for_two_hours() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.estimate.said("hard", NINE, NINE + 10 * MINUTE)
    assert desk.estimate.now().why == Said(NINE, NINE + 10 * MINUTE, "hard", desk.wall_ms)
    assert desk.estimate.day(*EVER).hard == (Hard(NINE, NINE + 10 * MINUTE, None),)
    desk.pass_by(2 * 3600 - 1)
    assert desk.estimate.now().hard
    desk.pass_by(1)
    assert not desk.estimate.now().hard


def test_a_word_is_said_when_it_is_said() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.pass_by(77)
    desk.estimate.said("hard", NINE, desk.wall_ms)
    assert desk.rows.words == [(NINE, desk.wall_ms, "hard", desk.wall_ms)]


def test_until_they_say_that_it_is_easy_or_take_it_back() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.estimate.said("hard", NINE, desk.wall_ms)
    desk.work(1200)
    easy = "easy", desk.wall_ms - 10 * MINUTE, desk.wall_ms
    desk.estimate.said(*easy)
    assert not desk.estimate.now().hard
    desk.estimate.unsaid(*easy)
    assert desk.estimate.now().hard
    desk.estimate.unsaid("hard", NINE, NINE + 10 * MINUTE)
    assert not desk.estimate.now().hard


def test_of_two_words_in_the_same_moment_the_second_counts() -> None:
    desk = Desk()
    desk.at("parser", 600)
    desk.estimate.said("hard", NINE, desk.wall_ms)
    desk.estimate.said("easy", NINE, desk.wall_ms)
    assert not desk.estimate.now().hard and desk.estimate.day(*EVER).hard == ()


def test_a_word_about_this_morning_says_nothing_about_now() -> None:
    desk = Desk()
    desk.pass_by(6 * 3600)
    desk.estimate.said("hard", NINE, NINE + 10 * MINUTE)
    assert not desk.estimate.now().hard


def test_easy_holds_for_as_long_as_what_it_is_about_goes_on() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    since = desk.seconds - 1000
    desk.estimate.struggling("E1", since, SameError(16))
    desk.estimate.said("easy", NINE + 200_000, desk.wall_ms)
    for _ in range(3 * 360):
        desk.work(10)
        desk.estimate.struggling("E1", since, SameError(99))
        assert not desk.estimate.now().hard
    assert desk.estimate.day(*EVER).hard == ()


@pytest.mark.parametrize(
    ("start_ms", "end_ms"),
    [(NINE, NINE), (-60_000, NINE), (0, 1 << 63), (NINE, NINE + 2 * HOUR)],
)
def test_nothing_can_be_said_of_what_is_no_stretch_of_time_or_not_yet(
    start_ms: int, end_ms: int
) -> None:
    desk = Desk()
    with pytest.raises(ValueError, match="ends after it begins"):
        desk.estimate.said("hard", start_ms, end_ms)
    assert desk.rows.words == []


def test_a_clock_that_was_set_back_since_does_not_keep_anybody_from_saying_it() -> None:
    desk = Desk()
    desk.at("parser", 600)
    end = desk.wall_ms
    desk.clock.jump_wall(-HOUR)
    desk.estimate.said("hard", NINE, end)
    assert desk.estimate.now().hard


def test_there_are_three_words() -> None:
    with pytest.raises(ValueError, match="'boring'"):
        Desk().estimate.said("boring", NINE - 60_000, NINE)  # type: ignore[arg-type]


# -- telling of a day -----------------------------------------------------------------


def test_a_day_has_what_reaches_into_it() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.at("letter", 1200)
    desk.at("mail", 100, "aside")
    first, second = desk.estimate.day(*EVER).pieces
    assert desk.estimate.day(0, second.start_ms).pieces == (first,)
    assert desk.estimate.day(second.start_ms, second.start_ms + 1).pieces == (second,)
    assert desk.estimate.day(0, NINE) == ((), (), ())
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    now = desk.estimate.day(desk.wall_ms - 1, desk.wall_ms + HOUR)
    assert len(now.pieces) == len(now.hard) == 1
    assert desk.estimate.day(desk.wall_ms, desk.wall_ms + HOUR) == ((), (), ())
    assert desk.estimate.day(0, NINE) == ((), (), ())
    assert [five.start_ms for five in desk.estimate.day(NINE + 1, NINE + FIVE + 1).fives] == [
        NINE, NINE + FIVE,
    ]


def weeks_of_work(desk: Desk) -> None:
    """From nine to five on each of the forty days before last Monday, and best until eleven."""

    monday = NINE - (NINE // (24 * HOUR) + 3) % 7 * 24 * HOUR
    for day in range(-40, 0):
        for place in range(8 * 12):
            row = 90 if place < 24 else 50, False
            desk.rows.by_five[monday + day * 24 * HOUR + place * FIVE] = row


def test_films_in_the_evening_are_told_and_belong_to_no_usual_day() -> None:
    desk, utc = Desk(), ZoneInfo("UTC")
    weeks_of_work(desk)
    usual = desk.estimate.usual_day(utc)
    evenings = [at + 11 * HOUR for at in desk.rows.by_five if at % (24 * HOUR) < 11 * HOUR]
    desk.rows.by_five |= dict.fromkeys(evenings, (100, True))
    desk.estimate.unsaid("hard", 0, 1)
    assert desk.estimate.usual_day(utc) == usual and usual[-1].minute == 16 * 60 + 30
    evening = desk.estimate.day(min(evenings), min(evenings) + HOUR).fives
    assert len(evening) == 12 and all(five.undivided == 1.0 and five.aside for five in evening)


async def test_the_usual_day_is_made_once_and_again_after_a_change() -> None:
    desk, zone, asked = Desk(), ZoneInfo("Asia/Shanghai"), 0
    weeks_of_work(desk)
    fives = desk.rows.fives

    def count(start_ms: int, end_ms: int) -> object:
        nonlocal asked
        asked += 1
        return fives(start_ms, end_ms)

    desk.rows.fives = count  # type: ignore[method-assign]
    usual = desk.estimate.usual_day(zone)
    assert usual == tuple(
        Usual(minute % 1440, 0.9 if minute < 19 * 60 else 0.5)
        for minute in range(17 * 60, 25 * 60, 30)
    )
    assert desk.estimate.usual_day(zone) == usual and asked == 1
    word = "not one thing", 0, desk.wall_ms
    desk.estimate.said(*word)
    assert desk.estimate.usual_day(zone) == () and asked == 2
    desk.estimate.unsaid(*word)
    assert desk.estimate.usual_day(zone) == usual and asked == 3
    # From another day on it may be another one.
    desk.pass_by(24 * 3600)
    assert desk.estimate.usual_day(zone) == usual and asked == 4
    # And whoever has landed in Berlin has another morning.
    berlin = desk.estimate.usual_day(ZoneInfo("Europe/Berlin"))
    assert (usual[0].minute, berlin[0].minute) == (17 * 60, 10 * 60) and asked == 5
    assert desk.estimate.usual_day(ZoneInfo("Europe/Berlin")) == berlin and asked == 5
    await desk.estimate.forget(0, desk.wall_ms - 24 * HOUR)
    assert desk.estimate.usual_day(zone) == ()


# -- forgetting -----------------------------------------------------------------------


async def test_a_day_that_is_forgotten_does_not_come_back_from_memory() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    desk.estimate.said("hard", NINE, NINE + MINUTE)
    await desk.estimate.forget(NINE - HOUR, NINE + 24 * HOUR)
    assert desk.estimate.now() == NOTHING
    began = desk.wall_ms
    desk.work(1000)
    desk.at("mail", 300, "aside")
    desk.pass_by(400)
    told = desk.estimate.day(*EVER)
    assert [piece.start_ms >= began for piece in told.pieces] == [True]
    assert min(five.start_ms for five in told.fives) >= began and told.hard == ()


async def test_what_was_in_front_minutes_ago_is_forgotten_too() -> None:
    desk = Desk()
    desk.at("mail", 130, "aside")
    desk.at("parser", 130)
    desk.at("letter", 60)
    assert desk.estimate.now().undivided < 0.5
    # The piece of mail is over. That it was in front is still remembered.
    await desk.estimate.forget(NINE, NINE + 100_000)
    desk.work(210)
    now = desk.estimate.now()
    assert now.piece == Piece(NINE + 330_000, NINE + 530_000, 200) and now.undivided == 1


async def test_what_has_been_hard_going_since_then_is_forgotten_too() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    desk.at("mail", 100, "aside")
    desk.at("parser", 300)
    desk.estimate.struggling("E1", desk.seconds - 1400, SameError(20))
    [hard] = desk.estimate.day(*EVER).hard
    await desk.estimate.forget(hard.start_ms, hard.start_ms + 1000)
    assert desk.estimate.day(*EVER).hard == () and not desk.estimate.now().hard


@pytest.mark.parametrize("gone", [30, 3600])
async def test_what_was_forgotten_does_not_come_back_after_a_kill(gone: int) -> None:
    """They forget this hour in its first minutes. What was open on the disk ended with it."""

    desk = Desk(NINE + 20 * MINUTE)
    desk.at("parser", 43 * 60)
    desk.estimate.struggling("E1", desk.seconds - 40 * 60, SameError(38))
    desk.work(10)
    assert open_pieces(desk) == [(NINE + 20 * MINUTE, NINE + HOUR, 2400, "#parser")]
    await desk.estimate.forget(NINE + HOUR, NINE + 2 * HOUR)
    assert desk.rows.still == ([], [])
    desk.pass_by(gone)
    desk = await again(desk)
    assert desk.estimate.now().piece is None
    told = desk.estimate.day(*EVER)
    assert told.pieces == told.hard == ()
    # Five minutes that are over were not asked to go.
    assert [five.end_ms for five in told.fives][-1] == NINE + HOUR


async def test_forgetting_another_day_leaves_the_present_alone() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    before, still = desk.estimate.now(), desk.rows.still
    await desk.estimate.forget(NINE - 24 * HOUR, NINE)
    await desk.estimate.forget(desk.wall_ms, desk.wall_ms + HOUR)
    await desk.estimate.forget(NINE + 24 * HOUR, NINE + 48 * HOUR)
    assert desk.estimate.now() == before and desk.rows.still == still != ([], [])
    assert len(desk.estimate.day(*EVER).fives) == 4


async def test_when_everything_is_erased_nothing_is_left_here_either() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    desk.estimate.struggling("E1", desk.seconds - 1000, SameError(16))
    weeks_of_work(desk)
    assert desk.estimate.usual_day(ZoneInfo("UTC"))
    async with desk.estimate.erased():
        desk.work(300)
    assert desk.estimate.now() == NOTHING and desk.estimate.usual_day(ZoneInfo("UTC")) == ()
    assert desk.estimate.day(*EVER) == ((), (), ())
    desk.pass_by(400)
    desk.estimate.now()
    assert desk.estimate.day(*EVER) == ((), (), ())


async def test_if_erasing_fails_the_present_goes_on() -> None:
    desk = Desk()
    desk.at("parser", 1200)
    with pytest.raises(OSError):
        async with desk.estimate.erased():
            raise OSError
    assert desk.estimate.now().deep


# -- what it keeps, and what it costs -------------------------------------------------


def everything_in(estimate: Estimate) -> list[object]:
    """Every object that it holds on to, but for the clock and the rows."""

    leave = {id(estimate._clock), id(estimate._rows), id(estimate._digest)}
    found: dict[int, object] = {}
    todo: list[object] = [estimate]
    while todo:
        one = todo.pop()
        if id(one) in found or id(one) in leave or isinstance(one, type) or callable(one):
            continue
        found[id(one)] = one
        # The keys of a dictionary that are mere texts are not among what it refers to.
        todo += [*gc.get_referents(one), *(one if isinstance(one, dict) else ())]
    return list(found.values())


def test_no_name_is_kept_not_even_in_memory() -> None:
    desk = Desk()
    desk.estimate._digest = lambda name: f"{hash(name):x}"
    desk.at("secret repository", 1200)
    desk.at("secret page", 30, "help")
    desk.at("secret mail", 30, "aside")
    desk.estimate.struggling("secret error", desk.seconds - 1000, SameError(16))
    texts = [one for one in everything_in(desk.estimate) if isinstance(one, str)]
    assert f"{hash('secret error'):x}" in texts
    assert not [text for text in texts if "secret" in text]


def a_day(estimate: Estimate, desk: Desk, turns_a_minute: float) -> None:
    """Nine hours: a touch every second, a question every ten, and lunch."""

    dice = random.Random(4)
    beside = [(f"page {n}", ("help", "work", "aside")[n % 3]) for n in range(12)]
    for second in range(9 * 3600):
        desk.pass_by(1)
        if 10_800 < second < 13_600:
            continue
        estimate.here()
        if dice.random() < turns_a_minute / 60:
            thing = ("parser", "work") if dice.random() < 0.5 else dice.choice(beside)
            estimate.turn(*thing)  # type: ignore[arg-type]
        if second % 10 == 0:
            estimate.now()


def test_a_day_of_nine_hours_takes_less_than_720_000_calls() -> None:
    """Of its own. The test, its dice and its clock make a quarter of a million besides."""

    desk, calls = Desk(), 0
    besides = {
        made.__code__.co_filename for made in (a_day, Desk.work, random.Random.choice, FakeClock.sleep)
    }

    def count(frame: FrameType, event: str, argument: object) -> None:
        nonlocal calls
        calls += event in ("call", "c_call") and frame.f_code.co_filename not in besides

    sys.setprofile(count)
    try:
        a_day(desk.estimate, desk, 2)
    finally:
        sys.setprofile(None)
    assert len(desk.rows.by_five) > 90
    assert 100_000 < calls < 720_000


@pytest.mark.parametrize("turns_a_minute", [2, 40])
def test_what_it_remembers_does_not_grow_with_the_day(turns_a_minute: float) -> None:
    desk = Desk()
    a_day(desk.estimate, desk, turns_a_minute)
    assert sum(sys.getsizeof(one) for one in everything_in(desk.estimate)) < 60_000


def test_windows_that_come_and_go_by_themselves_do_not_make_it_grow() -> None:
    desk = Desk()
    for number in range(100_000):
        desk.estimate.turn(f"window {number % 7}", reading=True)
        desk.pass_by(0.01)
        if number % 5_000 == 0:
            desk.estimate.here()
            desk.estimate.now()
        if number % 1_000 == 999:
            assert sum(sys.getsizeof(one) for one in everything_in(desk.estimate)) < 60_000


def test_a_microphone_that_goes_on_and_off_all_day_does_not_make_it_grow() -> None:
    desk = Desk()
    desk.at("parser")
    for _ in range(9 * 3600 // 6):
        desk.work(3, every=1)
        desk.estimate.gone("on a call")
        desk.pass_by(3)
        desk.estimate.back()
        desk.estimate.here()
    assert sum(sys.getsizeof(one) for one in everything_in(desk.estimate)) < 60_000
    now = desk.estimate.now()
    assert now.deep and now.piece is not None and now.piece.seconds == 9 * 3600 // 2
