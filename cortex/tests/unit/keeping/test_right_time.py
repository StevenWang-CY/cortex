"""When the clock on the wall is believed, and when nothing may go because of its age."""

from __future__ import annotations

import pytest

from cortex.application.clock import FakeClock
from cortex.services.keeping.right_time import RightTime
from cortex.tests.support.shelf import Shelf

HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS


class Mac:
    """One with a clock that somebody can set, on which Cortex is started and ended."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_797_944_400_000, mono_ns=10**15)
        self.shelf = Shelf()
        self.starts()

    def starts(self) -> None:
        self.time = RightTime(self.shelf, self.clock)

    async def runs(self, hours: int) -> bool:
        """With a look every hour. Returns what the last one says."""

        said = await self.time.is_believed()
        for _ in range(hours):
            self.clock.advance(wall_ms=HOUR_MS, monotonic_ns=HOUR_MS * 1_000_000)
            said = await self.time.is_believed()
        return said

    def is_off(self, days: float) -> None:
        self.clock.sleep(round(days * DAY_MS))
        self.starts()


@pytest.fixture
async def mac() -> Mac:
    """It has run for a while."""

    mac = Mac()
    assert await mac.runs(30)
    return mac


async def test_whoever_never_asked_before_waits_for_a_day() -> None:
    mac = Mac()
    assert not await mac.runs(23)
    assert await mac.runs(1)


async def test_a_night_changes_nothing_and_neither_does_a_clock_that_is_behind(mac: Mac) -> None:
    mac.is_off(1.5)
    assert await mac.runs(0)
    mac.clock.jump_wall(-300 * DAY_MS)
    assert await mac.runs(1)
    mac.is_off(1)
    assert await mac.runs(0)


@pytest.mark.parametrize("starts_again", [False, True])
async def test_one_that_is_far_ahead_has_to_stand_there_for_a_day(
    mac: Mac, starts_again: bool
) -> None:
    mac.clock.jump_wall(200 * DAY_MS)
    if starts_again:
        mac.starts()
    assert not await mac.runs(23)
    assert await mac.runs(1)


async def test_it_is_put_right_again_in_time(mac: Mac) -> None:
    mac.clock.jump_wall(200 * DAY_MS)
    assert not await mac.runs(20)
    mac.clock.jump_wall(-200 * DAY_MS)
    assert await mac.runs(0)
    mac.clock.jump_wall(200 * DAY_MS)
    assert not await mac.runs(23), "that is another time"


async def test_whoever_sets_it_again_and_again_waits_anew_each_time(mac: Mac) -> None:
    for _ in range(3):
        mac.clock.jump_wall(100 * DAY_MS)
        assert not await mac.runs(20)


async def test_after_a_holiday_a_second_start_on_another_day_is_enough(mac: Mac) -> None:
    mac.is_off(20)
    assert not await mac.runs(2)
    mac.starts()
    assert not await mac.runs(1), "the same day"
    mac.is_off(1)
    assert await mac.runs(0)


async def test_from_a_mac_that_runs_for_an_hour_a_week_something_goes_too(mac: Mac) -> None:
    said = []
    for _ in range(6):
        mac.is_off(7)
        said.append(await mac.runs(1))
    assert said == [False, True] * 3


async def test_an_earlier_doubt_says_nothing_for_a_clock_that_was_set_since(mac: Mac) -> None:
    mac.is_off(20)
    assert not await mac.runs(1)
    mac.clock.jump_wall(200 * DAY_MS)
    mac.is_off(0.1)
    assert not await mac.runs(1)


async def test_what_cannot_be_read_is_not_believed(mac: Mac) -> None:
    mac.starts()
    mac.shelf.broken = True
    assert not await mac.runs(1)
