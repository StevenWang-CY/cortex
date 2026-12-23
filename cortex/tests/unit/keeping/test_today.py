"""One document of the day, told to everybody when it has changed."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

from cortex.libs.schemas.views import DayView
from cortex.services.keeping.day import Day
from cortex.services.keeping.goals import FILE, Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.today import Today
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import HERE, Time, at
from cortex.tests.unit.keeping.test_day import Person, works
from cortex.tests.unit.keeping.test_rows import visit


class World:
    """The owners the day is made of, and everything that was told."""

    def __init__(self, shelf: Shelf, clock: Time, folder: Path) -> None:
        def later(who: Callable[[], None]) -> Callable[[], None]:
            return who

        self.told: list[DayView] = []
        self.clock = clock
        self.person = Person(clock)
        self.watched = False
        self.onlookers: list[bool] = []
        self.rows = Rows()
        changed = later(lambda: self.today.changed())
        self.quiet = Quiet(shelf, clock, lambda: HERE, changed)
        self.goals = Goals(folder / FILE, clock, lambda: HERE, changed)
        self.day = Day(
            shelf, clock, lambda: HERE,
            idle=self.person.idle, paused=lambda: self.quiet.paused, changed=changed,
            keep_days=92,
        )  # fmt: skip
        self.today = Today(
            clock, lambda: HERE, day=self.day, goals=self.goals, quiet=self.quiet,
            rows=self.rows.shown,
            watched=lambda: self.watched, onlookers=lambda: self.onlookers.append(self.watched),
            say=self.told.append,
        )  # fmt: skip


@pytest.fixture
async def world(shelf: Shelf, clock: Time, tmp_path: Path) -> AsyncIterator[World]:
    yield World(shelf, clock, tmp_path)


async def settled() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


async def test_it_is_made_of_what_everybody_keeps(world: World) -> None:
    world.goals.set("Write the chapter on clocks")
    world.rows.hear([visit("talk")])
    world.day.look()
    await works(world.day, world.clock, world.person, 30)
    world.day.spoke()
    view = world.today.view()
    assert (view.title, view.title_is_goal, view.day) == (
        "Write the chapter on clocks", True, "2026-12-22",
    )  # fmt: skip
    assert view.detail == "Thirty minutes on it, since 14:00."
    assert [(s.start, s.end) for s in view.table.strokes] == [(at(14), at(14, 30))]
    assert [mark.at for mark in view.table.marks] == [at(14, 30)]
    assert [row.title for row in view.pick_up] == ["The talk"]
    assert (view.recent_goals, view.quieted, view.hide_words) == (
        ("Write the chapter on clocks",), None, False,
    )  # fmt: skip
    assert [lane.label for lane in view.table.lanes] == ["This Mac"]


async def test_every_document_is_newer_than_the_one_before(world: World) -> None:
    first = world.today.view()
    assert world.today.view().rev > first.rev
    world.clock.jump_wall(-3_600_000)
    assert world.today.view().rev > first.rev + 1


async def test_several_changes_at_once_are_told_together(world: World) -> None:
    world.goals.set("Thesis")
    await world.quiet.hold("pause", 60)
    await settled()
    [view] = world.told
    assert view.quieted is not None
    assert (view.title, view.quieted.title) == ("Paused until 15:00.", "Paused until 15:00")


async def test_one_who_comes_at_that_moment_takes_no_news_from_the_others(world: World) -> None:
    world.today.view()
    await settled()
    world.goals.set("Thesis")
    assert world.today.view().title == "Thesis"
    await settled()
    assert [view.title for view in world.told] == ["Thesis"]


async def test_what_only_one_was_told_is_put_right_when_it_is_over(world: World) -> None:
    world.today.view()
    await world.quiet.hold("pause")
    seen = world.today.view()
    assert seen.quieted is not None
    await world.quiet.resume()
    await settled()
    [view] = world.told
    assert (view.quieted, view.rev > seen.rev) == (None, True)
    world.today.changed()
    await settled()
    assert len(world.told) == 1, "once is enough"


async def test_a_change_that_changes_nothing_is_not_told(world: World) -> None:
    world.today.view()
    for _ in range(2):
        world.clock.passes(1 / 60)
        world.today.changed()
        await settled()
    assert world.told == []
    world.goals.set("Thesis")
    for _ in range(2):
        world.clock.passes(1 / 60)
        world.today.changed()
        await settled()
    assert len(world.told) == 1


async def test_after_a_minute_the_marker_has_moved_and_that_is_news(world: World) -> None:
    before = world.today.view()
    world.clock.passes(1)
    world.today.changed()
    await settled()
    [view] = world.told
    assert (view.table.now or 0) - (before.table.now or 0) == 60_000


async def test_while_somebody_works_it_is_told_once_a_minute(world: World) -> None:
    for _ in range(5 * 6):
        world.clock.passes(1 / 6)
        world.person.touches()
        world.day.look()
        await settled()
    assert 5 <= len(world.told) <= 6


async def test_a_new_day_is_told_to_whoever_shows_yesterday_all_night(world: World) -> None:
    """It begins at four, and is told once."""

    async def days_told_after(minutes: int) -> list[str]:
        world.told.clear()
        world.clock.passes(minutes)
        world.today._look()
        await settled()
        return [view.day for view in world.told]

    world.goals.set("Thesis")
    await days_told_after(11 * 60)
    assert await days_told_after(2 * 60 + 59) == [], "it is a minute to four"
    assert await days_told_after(2) == ["2026-12-23"]
    assert await days_told_after(60) == []


async def test_the_words_are_left_out_while_others_can_see_the_screen(world: World) -> None:
    watching = asyncio.create_task(world.today.run())
    await settled()
    assert not world.told[-1].hide_words
    world.watched = True
    world.today.changed()
    await settled()
    assert world.told[-1].hide_words
    await world.quiet.hold("pause")
    await settled()
    assert world.told[-1].hide_words, "a pause does not make others look away"
    world.watched = False
    world.today.changed()
    await settled()
    assert not world.told[-1].hide_words
    watching.cancel()


async def test_whoever_comes_while_others_look_gets_no_words_before_anybody_has_noticed(
    world: World,
) -> None:
    world.watched = True
    assert world.today.view().hide_words
    assert world.today.watched()


async def test_whoever_shows_something_else_hears_when_others_come_and_go(world: World) -> None:
    for watched in (True, True, False, False):
        world.watched = watched
        looking = asyncio.create_task(world.today.run())
        await settled()
        looking.cancel()
    assert world.onlookers == [True, False]


async def test_a_pause_is_drawn_at_once_and_ends_the_stay(world: World) -> None:
    watching = asyncio.create_task(world.today.run())
    await settled()
    await works(world.day, world.clock, world.person, 10)
    await world.quiet.hold("pause")
    await settled()
    asked = world.person.asked
    await settled()
    assert (world.day.stay, world.person.asked) == (None, asked)
    await world.quiet.resume()
    await settled()
    assert world.day.stay is not None
    assert world.told[-1].quieted is None
    watching.cancel()


async def test_what_happens_while_the_day_is_written_down_is_not_missed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.quiet.hold("pause")
    writing, written = asyncio.Event(), asyncio.Event()

    async def keep() -> None:
        writing.set()
        await written.wait()

    monkeypatch.setattr(world.day, "keep", keep)
    watching = asyncio.create_task(world.today.run())
    await writing.wait()
    await world.quiet.resume()
    written.set()
    await settled()
    assert world.day.stay is not None, "and nobody waited for half a minute"
    watching.cancel()


async def test_if_nobody_can_say_who_is_there_it_is_asked_again_later(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []

    def look() -> float:
        asked.append(1)
        raise OSError("the system does not answer")

    monkeypatch.setattr(world.day, "look", look)
    watching = asyncio.create_task(world.today.run())
    await settled()
    world.today.changed()
    for _ in range(5):
        await settled()
    assert len(asked) == 2, "at the start, and after the news"
    watching.cancel()


async def test_past_days_come_in_pages(world: World, shelf: Shelf) -> None:
    for ago in range(40):
        start = at(9) - ago * 86_400_000
        day = HERE.moment(start).date().isoformat()
        await shelf.set_json(f"day:{day}", {"stays": [[start, start + 3_600_000]], "marks": []})
    await world.day.load()
    first = await world.today.past(None)
    assert (len(first.days), first.days[0].label, first.before) == (14, "Today", "2026-12-09")
    second = await world.today.past(first.before)
    assert second.days[0].date == "2026-12-08"
    last = await world.today.past(second.before)
    assert (len(last.days), last.days[0].date, last.before) == (12, "2026-11-24", None)
