"""The goal of today, and those of before."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from cortex.services.keeping.goals import LONGEST, MOST, Goal, Goals
from cortex.storage.database import StorageError
from cortex.storage.key_value_store import GOALS
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import Time, Told, at, this_morning


async def begin(shelf: Shelf, clock: Time, told: Told | None = None) -> Goals:
    goals = Goals(shelf, clock, lambda: this_morning(clock), told or Told())
    await goals.load()
    return goals


async def test_at_first_there_is_none(shelf: Shelf, clock: Time) -> None:
    goals = await begin(shelf, clock)
    assert (goals.current, goals.title, goals.recent()) == (None, "", [])


async def test_a_goal_is_what_was_typed(shelf: Shelf, clock: Time) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    await goals.set("  Write the   chapter on clocks ")
    assert goals.current == Goal("Write the chapter on clocks", at(14))
    assert (goals.title, told.times) == ("Write the chapter on clocks", 1)


async def test_an_empty_one_ends_it_and_it_can_be_chosen_again(shelf: Shelf, clock: Time) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    await goals.set("Thesis")
    await goals.set(" ")
    assert (goals.current, goals.recent(), told.times) == (None, ["Thesis"], 2)
    assert (await begin(shelf, clock)).current is None


async def test_the_goal_outlives_a_restart_on_the_same_day(shelf: Shelf, clock: Time) -> None:
    await (await begin(shelf, clock)).set("Thesis")
    clock.passes(5 * 60)
    assert (await begin(shelf, clock)).current == Goal("Thesis", at(14))


async def test_the_next_morning_there_is_none(shelf: Shelf, clock: Time) -> None:
    goals = await begin(shelf, clock)
    await goals.set("Thesis")
    clock.passes(13 * 60 + 59)
    assert goals.title == "Thesis"
    clock.passes(1)
    assert (goals.current, (await begin(shelf, clock)).current) == (None, None)
    assert goals.recent() == ["Thesis"]


async def test_it_holds_for_as_long_as_their_day_does(shelf: Shelf, clock: Time) -> None:
    """Also if they name it after four in the morning, and are still up."""

    began = [at(4)]
    goals = Goals(shelf, clock, lambda: began[0], Told())
    clock.passes(14.5 * 60)
    await goals.set("Migrate the database")
    clock.passes(60)
    assert goals.title == "Migrate the database"
    began[0] = at(5, day=23)
    assert goals.current is None


async def test_the_same_goal_again_was_not_begun_anew(shelf: Shelf, clock: Time) -> None:
    goals = await begin(shelf, clock)
    await goals.set("write thesis")
    clock.passes(60)
    await goals.set("Write Thesis")
    assert goals.current == Goal("Write Thesis", at(14))
    assert goals.recent() == ["Write Thesis"]


async def test_the_latest_goals_come_first_each_of_them_once(shelf: Shelf, clock: Time) -> None:
    goals = await begin(shelf, clock)
    for title in ("one", "two", "three", "One"):
        clock.passes(1)
        await goals.set(title)
    assert goals.recent() == ["One", "three", "two"] == (await begin(shelf, clock)).recent()


async def test_a_goal_is_a_line_and_there_are_not_ever_more_of_them(
    shelf: Shelf, clock: Time
) -> None:
    goals = await begin(shelf, clock)
    await goals.set("x" * 500)
    assert len(goals.title) == LONGEST
    for number in range(60):
        await goals.set(f"goal {number}")
    assert len(goals.recent()) == len((await begin(shelf, clock)).recent()) == MOST


async def test_what_older_versions_have_written_is_understood(shelf: Shelf, clock: Time) -> None:
    await shelf.set_json(GOALS, {
        "version": 1,
        "goals": [
            {"id": "a", "title": "older", "last_used_at": "2026-12-01T09:00:00+00:00", "metadata": {}},
            {"id": "b", "title": "newer", "last_used_at": "2026-12-20T09:00:00"},
            {"id": "c", "title": "", "last_used_at": "2026-12-20T09:00:00"},
            {"id": "d", "title": "never", "last_used_at": "one day"},
            "nonsense",
        ],
    })  # fmt: skip
    goals = await begin(shelf, clock)
    assert (goals.recent(), goals.current) == (["newer", "older"], None)


@pytest.mark.parametrize("kept", [{}, {"goals": 3, "current": []}, {"goals": None, "current": "x"}])
async def test_what_makes_no_sense_is_no_goal(
    shelf: Shelf, clock: Time, kept: dict[str, Any]
) -> None:
    await shelf.set_json(GOALS, kept)
    goals = await begin(shelf, clock)
    assert (goals.recent(), goals.title) == ([], "")


async def test_a_goal_holds_even_if_it_cannot_be_written_down(shelf: Shelf, clock: Time) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    shelf.broken = True
    await goals.set("Thesis")
    assert (goals.title, told.times) == ("Thesis", 1)


async def test_nobody_hears_of_a_goal_that_a_crash_could_still_undo(
    shelf: Shelf, clock: Time
) -> None:
    on_the_disk: list[str] = []
    goals = Goals(
        shelf, clock, lambda: this_morning(clock), lambda: on_the_disk.append(shelf.written[GOALS])
    )
    await goals.set("Thesis")
    await goals.learn([Goal("Taxes", at(9))])
    await goals.forget_between(0, at(10))
    await goals.set("")
    first, second, third, fourth = on_the_disk
    assert "Thesis" in first and "Taxes" not in first
    assert "Taxes" in second
    assert "Taxes" not in third and '"current": null' not in third
    assert '"current": null' in fourth


async def test_until_it_is_on_the_disk_everybody_else_knows_the_one_before(
    shelf: Shelf, clock: Time
) -> None:
    goals = await begin(shelf, clock)
    await goals.set("Thesis")
    goes_on = shelf.takes_its_time()
    setting = asyncio.create_task(goals.set("Taxes"))
    await asyncio.sleep(0)
    assert (goals.title, goals.recent()) == ("Thesis", ["Thesis"])
    goes_on.set()
    await setting
    assert (goals.title, goals.recent()) == ("Taxes", ["Taxes", "Thesis"])


async def test_one_from_another_mac_counts_as_said_and_is_known_once_it_is_on_the_disk_here(
    shelf: Shelf, clock: Time
) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    goals.take(Goal("Taxes", at(13)))
    assert (goals.said_last, goals.title, told.times) == (Goal("Taxes", at(13)), "", 0)
    await goals.keep()
    assert (goals.title, told.times) == ("Taxes", 1)


async def test_whoever_hears_of_one_that_could_not_be_written_down_hears_that_as_well(
    shelf: Shelf, clock: Time
) -> None:
    heard: list[tuple[str, bool]] = []
    goals = Goals(
        shelf, clock, lambda: this_morning(clock), lambda: heard.append((goals.title, goals.written))
    )
    shelf.broken = True
    await goals.set("Thesis")
    assert heard == [("Thesis", False)]


async def test_forgotten_goals_are_gone(shelf: Shelf, clock: Time) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    await goals.set("Thesis")
    with pytest.raises(RuntimeError):
        async with goals.forget():
            raise RuntimeError("something else could not be erased")
    assert goals.title == "Thesis"
    async with goals.forget():
        await shelf.delete(GOALS)
    assert (goals.current, goals.recent(), told.times) == (None, [], 2)
    assert (await begin(shelf, clock)).recent() == []


async def test_those_from_before_a_moment_can_be_erased_alone(shelf: Shelf, clock: Time) -> None:
    goals = await begin(shelf, clock)
    await goals.set("Thesis")
    clock.passes(60)
    await goals.set("Taxes")
    await goals.forget_between(0, at(14, 30))
    assert (goals.title, goals.recent()) == ("Taxes", ["Taxes"])
    await goals.forget_between(0, at(15, 1))
    assert (goals.title, goals.recent()) == ("", [])
    again = await begin(shelf, clock)
    assert (again.said_last, again.recent()) == (None, [])
    shelf.broken = True
    with pytest.raises(StorageError):
        await goals.forget_between(0, at(15, 2))


async def test_those_of_one_day_can_be_erased_alone(shelf: Shelf, clock: Time) -> None:
    """One that they were at on another day, too, belongs to that one from then on."""

    goals = await begin(shelf, clock)
    for title in ("Before", "Private", "Thesis"):
        await goals.set(title)
        clock.passes(60)
    clock.passes(20 * 60)
    await goals.set("After")
    private = Goal("private", at(16, 30))
    thesis = [Goal("thesis", at(12, day=21)), Goal("Thesis", at(11, day=20)), Goal("Thesis", at(16, 45))]
    await goals.forget_between(at(15), at(17), [private, *thesis, Goal("Before", at(14, 50))])
    for known in (goals, await begin(shelf, clock)):
        assert known.former == (
            Goal("After", at(13, day=23)), Goal("Before", at(14)), Goal("thesis", at(12, day=21)),
        )  # fmt: skip
        assert known.title == "After"
    assert "rivate" not in str(shelf.written)


async def test_the_one_that_holds_goes_on_once_today_is_erased(shelf: Shelf, clock: Time) -> None:
    told = Told()
    goals = await begin(shelf, clock, told)
    await goals.set("Private")
    clock.passes(60)
    await goals.set("Thesis")
    clock.passes(60)
    told.times = 0
    await goals.forget_between(at(4), at(16))
    for known in (goals, await begin(shelf, clock)):
        assert (known.current, known.former) == (Goal("Thesis", at(16)), (Goal("Thesis", at(16)),))
    assert told.times == 1
    # The next morning it does not hold any more, and then it is one of those of that day.
    clock.passes(24 * 60)
    await goals.forget_between(at(16), at(4, day=23))
    assert (goals.said_last, goals.recent()) == (None, [])
    assert "Thesis" not in str(shelf.written)


async def test_a_goal_set_while_everything_is_erased_brings_no_former_one_back(
    shelf: Shelf, clock: Time
) -> None:
    goals = await begin(shelf, clock)
    await goals.set("Thesis")
    async with goals.forget():
        await shelf.delete(GOALS)
        setting = asyncio.create_task(goals.set("something else"))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
    await setting
    assert "Thesis" not in (await begin(shelf, clock)).recent()
