"""A break is due after so much work, for those who want to be told, and once."""

from __future__ import annotations

import pytest

from cortex.libs.config.settings import InterventionConfig
from cortex.services.noticing import Look
from cortex.services.suggesting import Breaks

MINUTE = 60.0


class Day:
    """Somebody at work, seen every ten seconds."""

    def __init__(self, **settings: object) -> None:
        self.settings = InterventionConfig.model_validate(
            {"enable_focus_break_reminders": True, "focus_break_interval_minutes": 50, **settings}
        )
        self.breaks = Breaks(self.settings)
        self.now = 0.0

    def passes(self, minutes: float, *, working: bool = True, every: float = 10.0) -> bool:
        """Let time pass. Says whether a break is due at the end of it."""

        due = False
        for _ in range(round(minutes * MINUTE / every)):
            self.now += every
            due = self.breaks.see(Look(at=self.now, working=working, present=True))
        return due


def test_it_is_due_after_as_many_minutes_of_work_as_was_chosen() -> None:
    day = Day()
    day.passes(1 / 6)
    assert not day.passes(49.8)
    assert day.passes(0.2)
    assert day.breaks.worked == pytest.approx(50 * MINUTE)


def test_nobody_is_told_who_has_not_asked_for_it() -> None:
    day = Day(enable_focus_break_reminders=False)
    assert not day.passes(300)


def test_whoever_asks_for_it_later_is_told_of_the_work_until_then() -> None:
    day = Day(enable_focus_break_reminders=False)
    day.passes(60)
    day.settings.enable_focus_break_reminders = True
    assert day.passes(1 / 6)


def test_it_stays_due_until_it_was_offered() -> None:
    day = Day()
    day.passes(51)
    assert day.passes(10)
    day.breaks.offered()
    assert not day.passes(300)


def test_after_a_break_it_begins_anew() -> None:
    day = Day()
    day.passes(51)
    day.breaks.offered()
    day.breaks.taken()
    assert day.breaks.worked == 0
    assert not day.passes(49.9)
    assert day.passes(0.3)


def test_whoever_does_nothing_for_as_long_as_a_break_has_had_one() -> None:
    day = Day(focus_break_duration_seconds=300)
    day.passes(49)
    day.passes(5, working=False)
    assert not day.passes(49)
    assert day.breaks.worked < 50 * MINUTE


def test_a_short_rest_is_none_and_does_not_count_as_work() -> None:
    day = Day(focus_break_duration_seconds=300)
    day.passes(40)
    day.passes(3, working=False)
    day.passes(5)
    assert day.breaks.worked == pytest.approx(45 * MINUTE, abs=20)


def test_what_nobody_saw_counts_neither_as_work_nor_as_a_break() -> None:
    day = Day(focus_break_duration_seconds=300)
    day.passes(40)
    worked = day.breaks.worked
    day.now += 2 * MINUTE
    day.passes(1 / 6)
    assert day.breaks.worked == pytest.approx(worked)


def test_a_night_is_a_break() -> None:
    day = Day()
    day.passes(49)
    day.now += 9 * 60 * MINUTE
    assert not day.passes(5)
    assert day.breaks.worked == pytest.approx(5 * MINUTE, abs=20)
