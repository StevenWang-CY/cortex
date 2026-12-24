"""One document of the day, told to everybody when it has changed."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable

import pytest

from cortex.libs.schemas.views import DayView, Finding, PickUp
from cortex.services.keeping.day import Day
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.today import Elsewhere, Measured, Today
from cortex.services.presentation.facts import Begin, MacLane, Reading, Stay, Stretch
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import HERE, Time, at
from cortex.tests.unit.keeping.test_day import Person, works
from cortex.tests.unit.keeping.test_rows import visit


class World:
    """The owners the day is made of, and everything that was told."""

    def __init__(self, shelf: Shelf, clock: Time) -> None:
        def later(who: Callable[[], None]) -> Callable[[], None]:
            return who

        self.told: list[DayView] = []
        self.clock = clock
        self.person = Person(clock)
        self.watched = False
        self.onlookers: list[bool] = []
        self.pages = Rows()
        self.known = Measured()
        self.asked: list[tuple[int, int]] = []
        """For which time the estimate was asked."""
        self.before: Stretch | None = None
        self.place: Begin | None = None
        self.finding: Finding | None = None
        self.quiet_hours: tuple[int, int] | None = None
        self.others = Elsewhere()
        changed = later(lambda: self.today.changed())
        self.quiet = Quiet(shelf, clock, lambda: HERE, changed)
        self.goals = Goals(shelf, clock, lambda: HERE, changed)
        self.day = Day(
            shelf, clock, lambda: HERE,
            idle=self.person.idle, paused=lambda: self.quiet.paused, changed=changed,
        )  # fmt: skip
        self.today = Today(
            clock, lambda: HERE, day=self.day, goals=self.goals, quiet=self.quiet,
            measured=self._measured, before=lambda goal: self.before, onward=self,
            found=Found(self), watched=lambda: self.watched,
            onlookers=lambda: self.onlookers.append(self.watched), say=self.told.append,
            elsewhere=lambda since: self.others,
        )  # fmt: skip

    def _measured(self, start: int, end: int) -> Measured:
        self.asked.append((start, end))
        return self.known

    def rows(self, now: int) -> tuple[tuple[PickUp, ...], str | None]:
        return tuple(PickUp(id=page.title, title=page.title) for page in self.pages.latest(now)), None

    def begin(self) -> Begin | None:
        return self.place


class Found:
    def __init__(self, world: World) -> None:
        self._world = world

    def told(self) -> Finding | None:
        return self._world.finding

    @property
    def quiet(self) -> tuple[int, int] | None:
        return self._world.quiet_hours


@pytest.fixture
async def world(shelf: Shelf, clock: Time) -> AsyncIterator[World]:
    yield World(shelf, clock)


async def settled() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


async def test_it_is_made_of_what_everybody_keeps(world: World) -> None:
    await world.goals.set("Write the chapter on clocks")
    world.pages.hear([visit("talk")])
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
    await world.goals.set("Thesis")
    await world.quiet.hold("pause", 60)
    await settled()
    [view] = world.told
    assert view.quieted is not None
    assert (view.title, view.quieted.title) == ("Paused until 15:00.", "Paused until 15:00")


async def test_the_day_says_whether_somebody_can_end_the_quiet(world: World) -> None:
    """The quiet hours of a week end by themselves."""

    world.quiet.set_week({"tuesday": ((12, 18),)})
    hours = world.today.view().quieted
    await world.quiet.hold("quiet", 5 * 60)
    asked = world.today.view().quieted
    assert hours is not None and (hours.title, hours.by_hand) == ("No suggestions until 18:00", False)
    assert asked is not None and (asked.title, asked.by_hand) == ("No suggestions until 19:00", True)


async def test_one_who_comes_at_that_moment_takes_no_news_from_the_others(world: World) -> None:
    world.today.view()
    await settled()
    await world.goals.set("Thesis")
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
    await world.goals.set("Thesis")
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

    await world.goals.set("Thesis")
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


# -- what the estimate knows of it --------------------------------------------


async def works_on_the_thesis(world: World) -> None:
    await world.goals.set("Thesis")
    world.day.look()
    await works(world.day, world.clock, world.person, 60)
    world.known = Measured(
        [Reading(at(14, minute), 1.0) for minute in range(5, 60, 5)],
        [Stretch(at(14), at(15))],
        [Stretch(at(14, 10), at(14, 40), "the same error for 29 minutes")],
    )


async def test_what_is_known_of_the_time_is_drawn_and_said(world: World) -> None:
    await works_on_the_thesis(world)
    world.before = Stretch(at(9), at(10))
    view = world.today.view()
    assert view.detail == "One hour on it, since 14:00."
    [stroke] = view.table.strokes
    assert max(stroke.weight) == 100
    assert [line.text for line in view.table.underlined] == ["the same error for 29 minutes"]
    assert [part.told for part in view.table.parts].count(True) >= 1


async def test_one_document_asks_for_its_days_once(world: World) -> None:
    await works_on_the_thesis(world)
    world.asked.clear()
    world.today.view()
    assert world.asked == [(at(4), at(4) + 86_400_000)]


async def test_nothing_of_it_is_there_while_others_look(world: World) -> None:
    await works_on_the_thesis(world)
    world.watched, world.quiet_hours = True, (9, 11)
    world.finding = Finding(id="hours:9-11:found", title="9 to 11 is your deepest time.")
    view = world.today.view()
    assert (view.table.underlined, view.table.parts) == ((), ())
    assert not any(stroke.weight for stroke in view.table.strokes)
    assert "piece" not in view.model_dump_json() and "error" not in view.model_dump_json()
    past = await world.today.past(None)
    assert (past.finding, past.quiet) == (None, None)
    assert not any(stroke.weight for day in past.days for stroke in day.table.strokes)


async def test_where_tomorrow_could_begin_is_told_once_the_day_is_over(world: World) -> None:
    await works_on_the_thesis(world)
    world.place = Begin("a", "parser.py, line 88")
    assert world.today.view().begin is None
    await world.quiet.hold("day")
    begin = world.today.view().begin
    assert begin is not None and begin.title == "parser.py, line 88"


async def test_a_finding_stands_above_the_latest_days_and_its_hours_above_all_of_them(
    world: World, shelf: Shelf
) -> None:
    for day in range(40):
        start = at(14) - day * 86_400_000
        name = HERE.moment(start).date().isoformat()
        await shelf.set_json(f"day:{name}", {"stays": [[start, start + 3_600_000]], "marks": []})
    await world.day.load()
    world.finding = Finding(id="hours:9-11:found", title="9 to 11 is your deepest time.")
    world.quiet_hours = 9, 11
    world.asked.clear()
    first = await world.today.past(None)
    assert (first.finding, first.quiet) == (world.finding, (9, 11))
    second = await world.today.past(first.before)
    assert (second.finding, second.quiet) == (None, (9, 11))
    day = 86_400_000
    assert world.asked == [(at(4) - 13 * day, at(4) + day), (at(4) - 27 * day, at(4) - 13 * day)]


async def test_what_they_did_at_another_of_their_macs_is_of_the_day_as_well(world: World) -> None:
    day, studio = 86_400_000, MacLane("studio", "Mac Studio")
    world.clock.passes(120)
    now = world.clock.unix_ms()
    assert (world.today.worked(), world.today.since_spoke()) == (0, None)
    world.others = Elsewhere(
        lanes=[studio],
        stays=[Stay("studio", at(14), at(15)), Stay("studio", at(14) - 3 * day, at(15) - 3 * day)],
        marks=[("studio", now - 60_000)],
    )
    assert world.today.worked() == 60 * 60_000
    assert world.today.since_spoke() == 60
    assert world.today.stays() == await world.today.every_stay() == [*world.others.stays]
    assert [lane.label for lane in world.today.view().table.lanes] == ["This Mac", "Mac Studio"]
    past = await world.today.past(None)
    assert [day.date for day in past.days] == ["2026-12-22", "2026-12-19"]


async def test_the_days_around_a_moment_are_those_a_window_needs_anew(
    world: World, shelf: Shelf
) -> None:
    for day in range(40):
        start = at(14) - day * 86_400_000
        name = HERE.moment(start).date().isoformat()
        await shelf.set_json(f"day:{name}", {"stays": [[start, start + 3_600_000]], "marks": []})
    await world.day.load()
    for ago in (None, 0, 6):
        when = None if ago is None else at(14) - ago * 86_400_000
        assert (await world.today.days_with(when)).days[0].label == "Today"
    older = await world.today.days_with(at(14) - 20 * 86_400_000)
    assert older.days[0].date == "2026-12-02"
