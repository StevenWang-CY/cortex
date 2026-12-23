"""One answer to whether Cortex may speak or measure, whoever asked for quiet and when."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from cortex.libs.schemas.views import PauseAct
from cortex.link.shared import Pause
from cortex.services.keeping.quiet import Quiet
from cortex.services.presentation.quieted import tell_quiet
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import HERE, Time, Told, at


async def begin(shelf: Shelf, clock: Time, told: Told | None = None, **more: Path) -> Quiet:
    quiet = Quiet(shelf, clock, lambda: HERE, told or Told(), **more)
    await quiet.load()
    return quiet


async def test_at_first_nothing_is_quiet(shelf: Shelf, clock: Time, told: Told) -> None:
    quiet = await begin(shelf, clock, told)
    assert (quiet.now, quiet.on, quiet.paused, told.times) == (None, False, False, 0)


@pytest.mark.parametrize(
    ("act", "until", "paused"),
    [
        (PauseAct(kind="quiet", minutes=60), at(15), False),
        (PauseAct(kind="pause", minutes=15), at(14, 15), True),
        (PauseAct(kind="pause"), None, True),
        (PauseAct(kind="day"), at(4, day=23), True),
    ],
)
async def test_each_press_does_what_it_says(
    shelf: Shelf, clock: Time, told: Told, act: PauseAct, until: int | None, paused: bool
) -> None:
    quiet = await begin(shelf, clock, told)
    await quiet.press(act)
    assert quiet.now == Pause(act.kind, at(14), until)
    assert (quiet.on, quiet.paused, told.times) == (True, paused, 1)
    await quiet.press(PauseAct(kind="resume"))
    assert (quiet.now, quiet.paused, told.times) == (None, False, 2)


async def test_a_day_ended_after_midnight_begins_again_the_same_morning(
    shelf: Shelf, clock: Time
) -> None:
    clock.wall_unix_ms = at(1, 30, day=23)
    quiet = await begin(shelf, clock)
    await quiet.hold("day")
    assert quiet.now is not None and quiet.now.until == at(4, day=23)


async def test_it_ends_by_the_clock_on_the_wall(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold("pause", 60)
    clock.jump_wall(59 * 60_000)
    assert quiet.paused
    clock.jump_wall(60_000)
    assert not quiet.on


async def test_it_ends_by_the_clock_that_nobody_can_set(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold("pause", 60)
    clock.jump_wall(-5 * 3_600_000)
    clock.passes(59)
    assert quiet.paused
    clock.passes(1)
    assert not quiet.on


async def test_it_ends_while_the_mac_sleeps(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold("pause", 60)
    clock.jump_wall(-5 * 3_600_000)
    clock.sleep(60 * 60_000)
    assert not quiet.on


async def test_the_last_press_counts(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold("pause")
    await quiet.hold("quiet", 60)
    assert (quiet.on, quiet.paused) == (True, False)


async def test_everybody_hears_of_an_end_nobody_asked_for(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    quiet = await begin(shelf, clock, told)
    await quiet.hold("pause", 15)
    await quiet.look()
    assert told.times == 1
    clock.passes(15)
    await quiet.look()
    await quiet.look()
    assert told.times == 2


async def test_the_end_comes_while_nobody_presses_anything(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    quiet = await begin(shelf, clock, told)
    watching = asyncio.create_task(quiet.run())
    await asyncio.sleep(0)
    await quiet.hold("pause", 1)
    clock.passes(1 - 20 / 60_000)
    await quiet.look()
    await asyncio.sleep(0)
    clock.passes(20 / 60_000)
    async with asyncio.timeout(1):
        while told.times < 2:
            await asyncio.sleep(0.001)
    assert quiet.now is None
    watching.cancel()


# -- not now ----------------------------------------------------------------


async def test_not_now_keeps_the_next_suggestion_away_too(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.not_now()
    assert quiet.now == Pause("quiet", at(14), at(14, 15))


@pytest.mark.parametrize("asked", [("pause", None), ("pause", 5), ("quiet", 60)])
async def test_not_now_shortens_nothing(
    shelf: Shelf, clock: Time, asked: tuple[str, int | None]
) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold(*asked)
    held = quiet.now
    await quiet.not_now()
    assert quiet.now == held


async def test_not_now_can_make_a_quiet_time_longer(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    await quiet.hold("quiet", 5)
    await quiet.not_now()
    assert quiet.now is not None and quiet.now.until == at(14, 15)


# -- after a restart --------------------------------------------------------


@pytest.mark.parametrize(("kind", "minutes"), [("quiet", 60), ("pause", 60), ("pause", None), ("day", None)])
async def test_it_outlives_a_restart(
    shelf: Shelf, clock: Time, kind: str, minutes: int | None
) -> None:
    before = await begin(shelf, clock)
    await before.hold(kind, minutes)
    held = before.now
    clock.restart()
    clock.passes(20)
    assert (await begin(shelf, clock)).now == held


async def test_a_resume_outlives_a_restart(shelf: Shelf, clock: Time) -> None:
    before = await begin(shelf, clock)
    await before.hold("pause")
    await before.resume()
    assert (await begin(shelf, clock)).now is None


async def test_after_a_restart_it_still_ends_by_the_clock_that_nobody_can_set(
    shelf: Shelf, clock: Time
) -> None:
    await (await begin(shelf, clock)).hold("pause", 60)
    clock.restart()
    clock.jump_wall(-3 * 3_600_000)
    clock.passes(60)
    assert not (await begin(shelf, clock)).on


async def test_time_goes_on_while_the_mac_is_off(shelf: Shelf, clock: Time) -> None:
    await (await begin(shelf, clock)).hold("pause", 60)
    clock.reboot()
    clock.jump_wall(20 * 60_000)
    quiet = await begin(shelf, clock)
    assert quiet.now == Pause("pause", at(14), at(15))
    clock.jump_wall(-3 * 3_600_000)
    clock.passes(40)
    assert not quiet.on


async def test_a_clock_set_back_while_the_mac_was_off_makes_nothing_longer(
    shelf: Shelf, clock: Time
) -> None:
    before = await begin(shelf, clock)
    await before.hold("pause", 60)
    clock.reboot()
    clock.jump_wall(-10 * 3_600_000)
    quiet = await begin(shelf, clock)
    assert quiet.now is not None and quiet.now.until == clock.unix_ms() + 60 * 60_000


async def test_what_has_ended_does_not_come_back(shelf: Shelf, clock: Time) -> None:
    """It ended by the one clock. After the Mac is started again only the other is left."""

    before = await begin(shelf, clock)
    await before.hold("pause", 60)
    clock.jump_wall(-3 * 3_600_000)
    clock.passes(60)
    await before.look()
    clock.reboot()
    assert not (await begin(shelf, clock)).on


async def test_a_pause_holds_even_if_it_cannot_be_written_down(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    quiet = await begin(shelf, clock, told)
    shelf.broken = True
    await quiet.hold("pause")
    assert (quiet.paused, told.times) == (True, 1)
    assert not (await begin(shelf, clock)).on


async def test_a_pause_of_an_older_version_still_holds_and_is_taken_over_once(
    shelf: Shelf, clock: Time, tmp_path: Path
) -> None:
    older = tmp_path / "quiet_mode_history.json"
    older.write_text(json.dumps({"version": 1, "history": [1.0], "quiet_mode_indefinite": True}))
    quiet = await begin(shelf, clock, older=older)
    assert quiet.now == Pause("pause", at(14))
    await quiet.resume()
    assert not older.exists()
    assert not (await begin(shelf, clock, older=older)).on


@pytest.mark.parametrize("text", ["", "[]", "{", '{"quiet_mode_indefinite": "yes"}', "null"])
async def test_an_older_file_that_makes_no_sense_pauses_nothing(
    shelf: Shelf, clock: Time, tmp_path: Path, text: str
) -> None:
    older = tmp_path / "quiet_mode_history.json"
    older.write_text(text)
    assert not (await begin(shelf, clock, older=older)).on


# -- the week ---------------------------------------------------------------

TUESDAY = {"tuesday": ((12, 18),)}


async def test_quiet_hours_hold_back_suggestions_and_stop_no_sensor(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    quiet = await begin(shelf, clock, told)
    quiet.set_week(TUESDAY)
    assert (quiet.on, quiet.paused, told.times) == (True, False, 1)
    clock.passes(4 * 60)
    await quiet.look()
    assert (quiet.on, told.times) == (False, 2)


async def test_the_later_end_of_two_quiet_times_holds(shelf: Shelf, clock: Time) -> None:
    quiet = await begin(shelf, clock)
    quiet.set_week(TUESDAY)
    await quiet.hold("quiet", 60)
    assert quiet.now is not None and quiet.now.until == at(18)
    clock.passes(3 * 60 + 30)
    await quiet.hold("quiet", 60)
    assert quiet.now is not None and quiet.now.until == at(18, 30)


async def test_a_pause_in_quiet_hours_says_when_measuring_begins_again(
    shelf: Shelf, clock: Time
) -> None:
    quiet = await begin(shelf, clock)
    quiet.set_week(TUESDAY)
    await quiet.hold("pause", 15)
    assert quiet.now == Pause("pause", at(14), at(14, 15))


def test_nobody_wakes_up_for_what_does_not_change_by_itself(shelf: Shelf) -> None:
    async def told(time: PlayedTime) -> None:
        quiet = Quiet(shelf, time.clock, lambda: HERE, Told())
        watching = asyncio.create_task(quiet.run())
        assert await time.passes(3600) == []
        await quiet.hold("pause")
        assert await time.passes(3600) == []
        await quiet.hold("pause", 5)
        ends = time() + 5 * 60
        woke = await time.passes(3600)
        assert len(woke) <= 12
        assert ends < woke[-1] < ends + 0.1
        assert not quiet.on
        quiet.set_week({"monday": ((9, 11),)})
        assert len(await time.passes(3600)) <= 120, "a Mac that sleeps stops every timer"
        watching.cancel()

    in_played_time(told)


# -- in words ---------------------------------------------------------------

NOTHING = "Nothing is measured or suggested."


@pytest.mark.parametrize(
    ("pause", "title", "detail"),
    [
        (Pause("pause", at(15), at(16, 32)), "Paused until 16:32", NOTHING),
        (Pause("pause", at(15), at(14, 59, day=23)), "Paused until tomorrow at 14:59", NOTHING),
        (Pause("pause", at(15), at(1, day=23)), "Paused until 1:00", NOTHING),
        (Pause("pause", at(15)), "Paused", NOTHING),
        (
            Pause("pause", at(15, 20), at(16, 32), by="Mac Studio"),
            "Paused until 16:32", f"From Mac Studio, at 15:20. {NOTHING}",
        ),
        (Pause("quiet", at(15), at(15, 45)), "No suggestions until 15:45", ""),
        (Pause("quiet", at(15)), "No suggestions", ""),
        (Pause("day", at(15), at(4, day=23)), "Done for today", ""),
    ],
)  # fmt: skip
def test_it_is_said_in_a_few_words(pause: Pause, title: str, detail: str) -> None:
    said = tell_quiet(pause, at(15, 30), HERE)
    assert (said.kind, said.until, said.title, said.detail) == (pause.kind, pause.until, title, detail)


def test_the_evening_of_this_day_is_not_tomorrow() -> None:
    long = Pause("quiet", at(8), at(23))
    assert tell_quiet(long, at(8, 5), HERE).title == "No suggestions until 23:00"
