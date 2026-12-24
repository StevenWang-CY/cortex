"""A clock, a calendar and a disk for whoever keeps something."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from cortex.application.clock import FakeClock
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.services.presentation.words import MINUTE_MS, Calendar
from cortex.tests.support.shelf import Shelf

HERE = Calendar(ZoneInfo("Europe/Berlin"))


def at(hour: int, minute: int = 0, day: int = 22, month: int = 12) -> int:
    """A moment of a week in December 2026. The 22nd is a Tuesday."""

    return int(datetime(2026, month, day, hour, minute, tzinfo=HERE.zone).timestamp() * 1000)


def this_morning(clock: FakeClock, calendar: Calendar = HERE) -> int:
    """When the day began for somebody who sleeps at night."""

    return at_hour(day_of(clock.unix_ms(), calendar), NIGHT_ENDS, calendar)


class Time(FakeClock):
    """Passes in minutes, on both clocks."""

    def passes(self, minutes: float) -> None:
        self.advance(wall_ms=int(minutes * MINUTE_MS), monotonic_ns=int(minutes * MINUTE_MS * 1e6))


class Told:
    """Counts how often an owner said that something has changed."""

    def __init__(self) -> None:
        self.times = 0

    def __call__(self) -> None:
        self.times += 1


@pytest.fixture
def told() -> Told:
    return Told()


@pytest.fixture
def clock() -> Time:
    return Time(wall_unix_ms=at(14), mono_ns=10**15)


@pytest.fixture
def shelf() -> Shelf:
    return Shelf()
