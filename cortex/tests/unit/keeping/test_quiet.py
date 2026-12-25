"""One answer to whether Cortex may speak or measure, whoever asked for quiet and when."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import PauseAct
from cortex.link.shared import Pause
from cortex.services.keeping.quiet import Quiet
from cortex.services.presentation.quieted import tell_quiet
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import HERE, Time, Told, at


class Others:
    """The other Macs of this person, as far as a pause goes."""

    def __init__(self) -> None:
        self.belongs = self.is_open = False
        self.link = ""
        self.holds: Pause | None = None
        self.told: list[Pause | None] = []
        self.left: int | None = None
        """Of the last one, in milliseconds."""
        self.can_be_told = asyncio.Event()
        self.can_be_told.set()

    def are_linked(self, link: str = "a link") -> None:
        self.belongs = self.is_open = True
        self.link = link

    def held(self) -> Pause | None:
        return self.holds

    async def pause(self, pause: Pause, left: int | None) -> bool:
        self.left = left
        return await self._hear(pause)

    async def resume(self) -> bool:
        return await self._hear(None)

    async def _hear(self, pause: Pause | None) -> bool:
        await self.can_be_told.wait()
        self.told.append(pause)
        self.holds = pause
        return True


async def begin(shelf: Shelf, clock: Time, told: Told | None = None, **more: Any) -> Quiet:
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


class Hands:
    """When somebody has touched this Mac last, and how often anybody wanted to know."""

    def __init__(self, clock: Time) -> None:
        self._clock = clock
        self.asked = 0
        self.touch()

    def touch(self) -> None:
        self._last = self._clock.continuous_ns()

    def idle(self) -> float:
        self.asked += 1
        return (self._clock.continuous_ns() - self._last) / 1e9


async def looks_for(quiet: Quiet, clock: Time, minutes: int) -> None:
    for _ in range(minutes * 2):
        clock.passes(0.5)
        await quiet.look()


async def ends_the_night(shelf: Shelf, clock: Time, *, late: bool = True) -> tuple[Quiet, Hands]:
    """At ten past four, when by the clock another day has begun."""

    clock.wall_unix_ms = at(4, 10, day=23)
    hands = Hands(clock)
    quiet = await begin(shelf, clock, idle=hands.idle, was_over=lambda moment: late)
    await quiet.hold("day")
    assert quiet.now is not None and quiet.now.until == at(4, day=24), "at the most"
    return quiet, hands


async def test_a_night_that_was_ended_after_four_is_over_once_they_have_slept(
    shelf: Shelf, clock: Time
) -> None:
    quiet, hands = await ends_the_night(shelf, clock)
    for _ in range(8):
        # They clear up, and look at something else for a while.
        await looks_for(quiet, clock, 5)
        hands.touch()
    await looks_for(quiet, clock, 4 * 60 + 59)
    hands.touch()
    await quiet.look()
    assert quiet.paused, "that was a short sleep"
    await looks_for(quiet, clock, 6 * 60)
    assert quiet.paused, "nobody is back yet"
    hands.touch()
    clock.passes(0.1)
    await quiet.look()
    assert not quiet.paused


async def test_the_next_night_is_another_one(shelf: Shelf, clock: Time) -> None:
    quiet, hands = await ends_the_night(shelf, clock)
    await looks_for(quiet, clock, 8 * 60)
    hands.touch()
    await quiet.look()
    assert not quiet.paused
    # While nothing holds, nothing ends by itself. So nobody looks until something is pressed.
    clock.passes(15 * 60)
    hands.touch()
    await quiet.hold("day")
    await quiet.look()
    assert quiet.paused, "he has only just ended the day"
    await looks_for(quiet, clock, 8 * 60)
    hands.touch()
    await quiet.look()
    assert not quiet.paused


async def test_the_mac_may_sleep_as_well(shelf: Shelf, clock: Time) -> None:
    quiet, hands = await ends_the_night(shelf, clock)
    await looks_for(quiet, clock, 3)
    clock.sleep(9 * 3_600_000)
    hands.touch()
    await quiet.look()
    assert not quiet.paused


async def test_every_other_pause_goes_by_the_clock_and_asks_the_mac_nothing(
    shelf: Shelf, clock: Time
) -> None:
    quiet, hands = await ends_the_night(shelf, clock, late=False)
    await looks_for(quiet, clock, 10 * 60)
    hands.touch()
    await quiet.look()
    assert quiet.paused and hands.asked == 0
    await quiet.hold("pause")
    await looks_for(quiet, clock, 10 * 60)
    assert quiet.paused and hands.asked == 0


@pytest.mark.parametrize("cortex", ["goes on", "is started again"])
@pytest.mark.parametrize("kind", ["pause", "quiet"])
@pytest.mark.parametrize("hours", [24, 1, -1, -24])
async def test_it_lasts_as_long_as_was_asked_for_whatever_the_clock_on_the_wall_says(
    shelf: Shelf, clock: Time, told: Told, hours: int, kind: str, cortex: str
) -> None:
    """Somebody sets it, or it was wrong. What is told is the hour that it will show in the end."""

    quiet = await begin(shelf, clock, told)
    await quiet.hold(kind, 90)
    clock.passes(30)
    clock.jump_wall(set_by := hours * 3_600_000)
    if cortex == "is started again":
        clock.restart()
        quiet = await begin(shelf, clock, told)
    assert quiet.on, "also before anybody has looked"
    times = told.times
    await quiet.look()
    assert quiet.now == quiet.told == Pause(kind, at(14) + set_by, at(15, 30) + set_by)
    assert told.times == times + 1
    await quiet.look()
    assert told.times == times + 1
    clock.passes(59)
    assert quiet.on
    clock.passes(1)
    assert not quiet.on


async def test_a_clock_that_is_only_put_right_a_little_changes_nothing(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    """macOS does so all the time, and nobody reads seconds."""

    quiet = await begin(shelf, clock, told)
    await quiet.hold("pause", 60)
    for _ in range(3):
        clock.jump_wall(6_000)
        await quiet.look()
    assert quiet.now == Pause("pause", at(14), at(15)) and told.times == 1


@pytest.mark.parametrize(("now", "ends"), [
    (at(21, 30, day=21), at(4, day=22)), (at(23, 30), at(4, day=23)), (at(3, 59, day=23), at(4, day=23)),
    (at(4, day=23), None), (at(22, 30, day=23), None),
])  # fmt: skip
async def test_a_day_that_somebody_has_ended_ends_at_four_by_the_clock_on_the_wall(
    shelf: Shelf, clock: Time, told: Told, now: int, ends: int | None
) -> None:
    """If that shows another day, it is another day, on every page."""

    clock.wall_unix_ms = at(22)
    quiet = await begin(shelf, clock, told)
    await quiet.hold("day")
    clock.passes(30)
    clock.jump_wall(now - clock.unix_ms())
    await quiet.look()
    if ends is None:
        assert quiet.now is None
        return
    assert quiet.now == Pause("day", now - 30 * 60_000, ends)
    clock.passes((ends - now) / 60_000 - 1)
    await quiet.look()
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


@pytest.mark.parametrize("meanwhile", ["it is put right", "nobody has noticed", "a day goes by"])
async def test_after_a_restart_of_the_mac_the_clock_on_the_wall_decides_again(
    shelf: Shelf, clock: Time, meanwhile: str
) -> None:
    """It had been set a day ahead before. Nothing else says how long the Mac was off."""

    before = await begin(shelf, clock)
    await before.hold("pause", 90)
    clock.passes(30)
    clock.jump_wall(24 * 3_600_000)
    await before.look()
    clock.reboot()
    clock.jump_wall({"it is put right": -1440 + 5, "nobody has noticed": 5, "a day goes by": 1440}[meanwhile] * 60_000)
    quiet = await begin(shelf, clock)
    left = {"it is put right": 60, "nobody has noticed": 55, "a day goes by": 0}[meanwhile]
    if left:
        assert quiet.now is not None and quiet.now.until == clock.unix_ms() + left * 60_000, "never longer"
    clock.passes(left)
    assert not quiet.on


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


async def test_whoever_measures_stops_before_it_is_on_the_disk_and_the_others_hear_of_it_after(
    shelf: Shelf, clock: Time
) -> None:
    """A camera waits for no disk. And nobody is told of a pause that a crash could still undo."""

    heard: list[tuple[str, str | None]] = []

    def hears(who: str) -> Callable[[], None]:
        return lambda: heard.append((who, json.loads(shelf.written.get("quiet", "{}")).get("kind")))

    others = Others()
    others.belongs = True
    quiet = Quiet(shelf, clock, lambda: HERE, hears("told"), stop=hears("stops"), all_macs=others)
    await quiet.hold("pause", 60)
    assert heard == [("stops", None), ("told", "pause")]
    heard.clear()
    await quiet.resume()
    await quiet.hold("quiet", 60)
    assert heard == [("told", None), ("told", "quiet")]
    heard.clear()
    clock.passes(60)
    await quiet.look()
    assert heard == [("told", None)], "it has ended by itself"
    heard.clear()
    others.is_open, others.holds = True, Pause("pause", at(15), None, "Mac Studio")
    await quiet.look()
    assert heard[-2:] == [("stops", None), ("told", "pause")]


async def test_a_request_holds_before_it_is_on_the_disk_but_whoever_asks_meanwhile_is_not_told(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    quiet = await begin(shelf, clock, told)
    goes_on = shelf.takes_its_time()
    asking = asyncio.create_task(quiet.hold("quiet", 60))
    await asyncio.sleep(0)
    await quiet.look()
    assert quiet.on and (quiet.told, told.times) == (None, 0)
    goes_on.set()
    await asking
    assert (quiet.told, quiet.by_hand, told.times) == (quiet.now, True, 1)
    goes_on = shelf.takes_its_time()
    resuming = asyncio.create_task(quiet.resume())
    await asyncio.sleep(0)
    await quiet.look()
    assert not quiet.on and quiet.told is not None and (quiet.by_hand, told.times) == (True, 1)
    goes_on.set()
    await resuming
    assert (quiet.told, quiet.by_hand, told.times) == (None, False, 2)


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
    assert not older.exists(), "nobody reads it any more, whatever was in it"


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


async def test_what_somebody_has_asked_for_they_can_end_and_the_hours_of_the_week_go_on(
    shelf: Shelf, clock: Time
) -> None:
    quiet = await begin(shelf, clock)
    assert not quiet.by_hand
    quiet.set_week(TUESDAY)
    assert quiet.on and not quiet.by_hand
    clock.passes(3 * 60 + 50)
    await quiet.not_now()
    assert quiet.by_hand and quiet.now is not None and quiet.now.until == at(18, 5)
    await quiet.resume()
    assert not quiet.by_hand and quiet.now is not None and quiet.now.until == at(18)


async def test_a_pause_in_quiet_hours_says_when_measuring_begins_again(
    shelf: Shelf, clock: Time
) -> None:
    quiet = await begin(shelf, clock)
    quiet.set_week(TUESDAY)
    await quiet.hold("pause", 15)
    assert quiet.now == Pause("pause", at(14), at(14, 15))


# -- with other Macs ---------------------------------------------------------


async def test_what_was_over_before_this_mac_was_linked_is_nobodys_business(
    shelf: Shelf, clock: Time
) -> None:
    others = Others()
    quiet = await begin(shelf, clock, all_macs=others)
    await quiet.hold("pause", 60)
    await quiet.resume()
    others.are_linked()
    others.holds = Pause("pause", at(14), at(15), "Mac Studio")
    await quiet.look()
    assert others.told == [] and quiet.now == others.holds


async def test_a_press_while_another_is_being_told_is_told_as_well(shelf: Shelf, clock: Time) -> None:
    others = Others()
    others.are_linked()
    quiet = await begin(shelf, clock, all_macs=others)
    others.can_be_told.clear()
    first = asyncio.create_task(quiet.hold("pause", 60))
    await asyncio.sleep(0)
    second = asyncio.create_task(quiet.hold("quiet", 30))
    await asyncio.sleep(0)
    assert quiet.on and not quiet.paused, "here the last one holds at once"
    others.can_be_told.set()
    await asyncio.gather(first, second)
    assert others.told[-1] == Pause("quiet", at(14), at(14, 30)) == quiet.now


async def test_what_was_pressed_before_they_could_be_told_goes_before_what_they_say(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    others = Others()
    others.belongs = True
    quiet = await begin(shelf, clock, told, all_macs=others)
    await quiet.hold("pause", 60)
    others.is_open, others.holds = True, Pause("quiet", at(13), at(18), "Mac Studio")
    assert quiet.paused, "they have not heard of it yet"
    await quiet.look()
    assert others.told == [Pause("pause", at(14), at(15))] and quiet.paused
    others.holds = None  # Somebody has pressed Resume there.
    await quiet.look()
    assert quiet.now is None and others.told[1:] == []


async def test_a_pause_is_told_in_every_link_and_as_much_as_is_left_of_it(
    shelf: Shelf, clock: Time, told: Told
) -> None:
    """The relay has lost its memory, say, and they are linked anew."""

    others = Others()
    quiet = await begin(shelf, clock, told, all_macs=others)
    await quiet.hold("pause", 60)
    others.are_linked("the first")
    clock.passes(20)
    await quiet.look()
    assert (len(others.told), others.left) == (1, 40 * 60_000)
    await quiet.look()
    assert len(others.told) == 1, "they know"
    for number, again in enumerate((False, True), start=2):
        # It is over, and nobody there knows of anything. The next one may begin before this Mac has
        # noticed, or after Cortex was started again.
        others.are_linked(f"number {number}")
        others.holds = None
        if again:
            quiet = await begin(shelf, clock, told, all_macs=others)
        assert quiet.paused, "nobody has lifted it"
        clock.passes(10)
        await quiet.look()
        assert others.told[-1] == Pause("pause", at(14), at(15)) and len(others.told) == number
    others.holds = None  # Somebody has pressed Resume there.
    await quiet.look()
    assert quiet.now is None and len(others.told) == 3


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
