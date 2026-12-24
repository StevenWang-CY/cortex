"""When somebody was last on the goal that they have now, on this Mac and before they named it."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from cortex.libs.schemas.session_report import SessionReport
from cortex.services.following import LastOnIt
from cortex.services.presentation.facts import Stretch
from cortex.services.presentation.words import MINUTE_MS, Calendar

TODAY = datetime(2026, 12, 22, 9, tzinfo=UTC)


class World:
    """What was worked on in the weeks before."""

    def __init__(self) -> None:
        self.reports: list[SessionReport] = []
        self.asked: list[tuple[int, int]] = []
        self.films: list[Stretch] = []
        self.changes = 0
        self.tasks: list[asyncio.Task[object]] = []
        self.last = LastOnIt(
            self._between, lambda start, end: self.films, lambda: Calendar(UTC),
            spawn=self._spawn, changed=self._changed,
        )  # fmt: skip

    def was_on(self, goal: str | None, ago: int, minutes: int, hour: float = 9) -> None:
        start = TODAY.replace(hour=0) - timedelta(days=ago) + timedelta(hours=hour)
        self.reports.append(
            SessionReport(
                session_id=f"s{len(self.reports)}", start_time=start,
                end_time=start + timedelta(minutes=minutes), duration_seconds=60 * minutes,
                goal_title=goal,
            )  # fmt: skip
        )

    async def _between(self, start: int, end: int) -> Sequence[SessionReport]:
        self.asked.append((start, end))
        return [
            report for report in sorted(self.reports, key=lambda report: report.start_time)
            if start <= report.start_time.timestamp() * 1000 < end
        ]

    def _spawn(self, work: Coroutine[Any, Any, object], name: str) -> None:
        self.tasks.append(asyncio.create_task(work))

    def _changed(self) -> None:
        self.changes += 1

    async def finds(self, goal: str, since: int | None = None) -> Stretch | None:
        """They name it at nine, or then."""

        now = at(0, 9) if since is None else since
        self.last.of(goal, now)
        await asyncio.gather(*self.tasks)
        return self.last.of(goal, now)


@pytest.fixture
def world() -> World:
    return World()


def at(ago: int, hour: float) -> int:
    day = TODAY.replace(hour=0) - timedelta(days=ago)
    return round((day + timedelta(hours=hour)).timestamp() * 1000)


async def test_it_is_the_last_day_with_ten_minutes_on_it(world: World) -> None:
    world.was_on("Write the parser", 5, 120)
    world.was_on("write  the PARSER", 3, 50, hour=9)
    world.was_on("Something else", 3, 30, hour=10)
    world.was_on("Write the parser", 3, 20, hour=11)
    world.was_on("Write the parser", 1, 9)
    world.was_on("Write the parser", 0, 60)
    assert world.last.of("Write the parser", at(0, 9)) is None, "somebody has only just gone to look"
    found = await world.finds("Write the parser")
    assert found == Stretch(at(3, 11 + 20 / 60) - 70 * MINUTE_MS, at(3, 11 + 20 / 60))
    assert world.changes == 1


async def test_whoever_takes_it_up_again_on_the_same_day_is_told_of_that(world: World) -> None:
    """And not that it has just begun."""

    world.was_on("Fix the login bug", 1, 45)
    world.was_on("Fix the login bug", 0, 80, hour=9)
    world.was_on("Review pull request 412", 0, 40, hour=10.5)
    found = await world.finds("Fix the login bug", at(0, 11.5))
    assert found == Stretch(at(0, 9), at(0, 9) + 80 * MINUTE_MS)
    # What has begun with the name itself is not before it, also if somebody looks a while later.
    world.was_on("Fix the login bug", 0, 90, hour=11.49)
    world.last.forget()
    found = await world.finds("Fix the login bug", at(0, 11.5))
    assert found is not None and found.end - found.start < 81 * MINUTE_MS


async def test_a_film_with_a_goal_that_nobody_took_back_was_no_work_on_it(world: World) -> None:
    world.was_on("Write the parser", 1, 240, hour=14)
    world.was_on("Write the parser", 1, 134, hour=18.75)
    world.films = [Stretch(at(1, 18.75), at(1, 21))]
    found = await world.finds("Write the parser")
    assert found == Stretch(at(1, 14), at(1, 18))


async def test_two_goals_with_most_words_in_common_are_two(world: World) -> None:
    world.was_on("Fix the login bug", 1, 80)
    world.was_on("Review pull request 412", 1, 40, hour=11)
    world.was_on("写论文第二章", 1, 40, hour=14)
    for goal in ("Fix the payment bug", "Review pull request 398", "写论文第三章"):
        assert await world.finds(goal) is None
    assert await world.finds("Login bug") is not None


async def test_nothing_is_found_of_what_was_never_done(world: World) -> None:
    world.was_on("Something else", 3, 120)
    world.was_on(None, 2, 120)
    assert await world.finds("Write the parser") is None
    assert world.changes == 0
    for _ in range(5):
        world.last.of("Write the parser", at(0, 9))
    assert len(world.asked) == 13, "it is looked up once"


async def test_it_is_looked_up_anew_for_another_goal_and_when_it_is_named_again(
    world: World,
) -> None:
    world.was_on("Write the parser", 2, 60)
    assert await world.finds("Write the parser")
    world.asked.clear()
    assert await world.finds("write the parser")
    assert world.asked == []
    world.was_on("Write the parser", 0, 60)
    found = await world.finds("Write the parser", at(0, 33))
    assert found is not None and found.end == at(0, 10)
    assert await world.finds("") is None


async def test_what_was_asked_for_before_does_not_count_for_the_next_goal(world: World) -> None:
    world.was_on("Write the parser", 2, 60)
    world.last.of("Write the parser", at(0, 9))
    assert await world.finds("Something else") is None
