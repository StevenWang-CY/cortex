"""When somebody was last on the goal of today, on an earlier day and on this Mac."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.session_report import SessionReport
from cortex.services.following import LastOnIt
from cortex.services.following.before import is_the_same_goal
from cortex.services.keeping.session_files import Found
from cortex.services.presentation.facts import Stretch
from cortex.services.presentation.words import MINUTE_MS, Calendar

TODAY = datetime(2026, 12, 22, 9, tzinfo=UTC)


class World:
    """What was worked on in the weeks before."""

    def __init__(self) -> None:
        self.reports: list[SessionReport] = []
        self.asked: list[tuple[int, int]] = []
        self.changes = 0
        self.tasks: list[asyncio.Task[object]] = []
        self.clock = FakeClock(wall_unix_ms=round(TODAY.timestamp() * 1000), mono_ns=10**15)
        self.last = LastOnIt(
            self, self.clock, lambda: Calendar(UTC), spawn=self._spawn, changed=self._changed
        )

    def was_on(self, goal: str | None, ago: int, minutes: int, hour: float = 9) -> None:
        start = TODAY.replace(hour=0) - timedelta(days=ago) + timedelta(hours=hour)
        self.reports.append(
            SessionReport(
                session_id=f"s{len(self.reports)}", start_time=start,
                end_time=start + timedelta(minutes=minutes), duration_seconds=60 * minutes,
                goal_title=goal,
            )  # fmt: skip
        )

    async def keep(self, report: SessionReport) -> None:
        raise AssertionError("nobody writes anything here")

    async def between(self, start: int, end: int) -> Found:
        self.asked.append((start, end))
        return Found(tuple(
            report for report in sorted(self.reports, key=lambda report: report.start_time)
            if start <= report.start_time.timestamp() * 1000 < end
        ))

    def _spawn(self, work: Coroutine[Any, Any, object], name: str) -> None:
        self.tasks.append(asyncio.create_task(work))

    def _changed(self) -> None:
        self.changes += 1

    async def finds(self, goal: str) -> Stretch | None:
        self.last.of(goal)
        await asyncio.gather(*self.tasks)
        return self.last.of(goal)


@pytest.fixture
def world() -> World:
    return World()


def at(ago: int, hour: float) -> int:
    day = TODAY.replace(hour=0) - timedelta(days=ago)
    return round((day + timedelta(hours=hour)).timestamp() * 1000)


async def test_it_is_the_last_earlier_day_with_ten_minutes_on_it(world: World) -> None:
    world.was_on("Write the parser", 5, 120)
    world.was_on("write  the PARSER", 3, 50, hour=9)
    world.was_on("Something else", 3, 30, hour=10)
    world.was_on("Write the parser", 3, 20, hour=11)
    world.was_on("Write the parser", 1, 9)
    world.was_on("Write the parser", 0, 60)
    assert world.last.of("Write the parser") is None, "somebody has only just gone to look"
    found = await world.finds("Write the parser")
    assert found == Stretch(at(3, 11 + 20 / 60) - 70 * MINUTE_MS, at(3, 11 + 20 / 60))
    assert world.changes == 1


async def test_a_goal_of_the_same_name_is_it_before_one_that_is_only_alike(world: World) -> None:
    world.was_on("Write the parser", 4, 90)
    world.was_on("Write the parser tests", 1, 60)
    found = await world.finds("Write the parser")
    assert found is not None and found.end == at(4, 10.5)
    found = await world.finds("Write the parser today")
    assert found is not None and found.end == at(1, 10), "none is called just that"


async def test_nothing_is_found_of_what_was_never_done(world: World) -> None:
    world.was_on("Something else", 3, 120)
    world.was_on(None, 2, 120)
    assert await world.finds("Write the parser") is None
    assert world.changes == 0
    for _ in range(5):
        world.last.of("Write the parser")
    assert len(world.asked) == 13, "it is looked up once"


async def test_it_is_looked_up_anew_for_another_goal_and_on_another_day(world: World) -> None:
    world.was_on("Write the parser", 2, 60)
    assert await world.finds("Write the parser")
    world.asked.clear()
    assert await world.finds("write the parser")
    assert world.asked == []
    world.was_on("Write the parser", 0, 60)
    world.clock.advance(wall_ms=24 * 60 * MINUTE_MS)
    found = await world.finds("Write the parser")
    assert found is not None and found.end == at(0, 10)
    assert await world.finds("") is None


async def test_what_was_asked_for_before_does_not_count_for_the_next_goal(world: World) -> None:
    world.was_on("Write the parser", 2, 60)
    world.last.of("Write the parser")
    assert await world.finds("Something else") is None


@pytest.mark.parametrize(
    ("now", "before", "same"),
    [
        ("Write the parser", "write   the Parser", True),
        ("Write chapter two", "Write the chapter", True),
        ("Write chapter two", "Read a book", False),
        ("Fix login", "Fix the search", False),
        ("Parser", "Write the parser", True),
        ("Write the parser", "Parser", False),
        ("Write the parser", "Test the parser", False),
        ("Write the parser", "Write a parser for it", True),
        ("On my own", "On our own", True),
        ("For this", "For that", False),
        ("写完分布式系统那一章", "分布式系统那一章", True),
        ("写完分布式系统那一章", "看电影", False),
        ("", "Write the parser", False),
    ],
)
def test_the_same_goal_may_have_another_name(now: str, before: str, same: bool) -> None:
    assert is_the_same_goal(now, before) is same
