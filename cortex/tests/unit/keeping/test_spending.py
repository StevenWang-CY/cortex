"""Limits that hold over restarts, sleep, and clocks that somebody has set."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from cortex.libs.ports.spending import MICROS, NotKept, Spending, Spent, Verdict
from cortex.services.keeping.spending import OneMac
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import Time

ENOUGH = Verdict(False, "enough")
HOUR_AND_A_BIT = 62
"""Minutes. The window is a little longer than an hour, because clocks differ."""


async def begin(
    shelf: Shelf, clock: Time, *, an_hour: int | None = 2, dollars: float | None = 1.5,
    older: Path | None = None,
) -> OneMac:  # fmt: skip
    limits = OneMac(shelf, clock, older=older)
    await limits.load()
    limits.set_limits(
        an_hour=an_hour, micros=None if dollars is None else round(dollars * MICROS)
    )
    return limits


async def test_it_stands_behind_the_port(shelf: Shelf, clock: Time) -> None:
    limits: Spending = await begin(shelf, clock)
    assert limits.may_speak() == Verdict(True)


async def test_nothing_may_be_used_before_the_limits_are_known(shelf: Shelf, clock: Time) -> None:
    limits = OneMac(shelf, clock)
    assert limits.may_speak() == ENOUGH
    assert not await limits.reserve(1)


# -- speaking ---------------------------------------------------------------


async def test_so_often_in_any_hour_and_not_more(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock)
    assert await limits.speak("error") == Verdict(True)
    clock.passes(50)
    assert await limits.speak("error") == Verdict(True)
    assert (limits.may_speak(), await limits.speak("error")) == (ENOUGH, ENOUGH)
    clock.passes(12)
    assert await limits.speak("error") == Verdict(True)
    assert limits.may_speak() == ENOUGH


async def test_asking_takes_nothing(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, an_hour=1)
    for _ in range(5):
        assert limits.may_speak().may
    assert (await limits.speak("error")).may


async def test_a_restart_fills_nothing_up(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, an_hour=1)
    await limits.speak("error")
    clock.restart()
    clock.jump_wall(5 * 3_600_000)
    assert (await begin(shelf, clock, an_hour=1)).may_speak() == ENOUGH
    clock.passes(HOUR_AND_A_BIT)
    assert (await begin(shelf, clock, an_hour=1)).may_speak().may


async def test_sleep_counts(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, an_hour=1)
    await limits.speak("error")
    clock.sleep(HOUR_AND_A_BIT * 60_000)
    assert limits.may_speak().may


async def test_while_the_mac_is_off_the_clock_on_the_wall_goes_on(
    shelf: Shelf, clock: Time
) -> None:
    await (await begin(shelf, clock, an_hour=1)).speak("error")
    clock.reboot()
    clock.jump_wall(30 * 60_000)
    limits = await begin(shelf, clock, an_hour=1)
    assert limits.may_speak() == ENOUGH
    clock.passes(HOUR_AND_A_BIT - 30)
    assert limits.may_speak().may


async def test_if_nobody_can_tell_how_long_it_was_off_all_of_it_counts_as_used_just_now(
    shelf: Shelf, clock: Time
) -> None:
    await (await begin(shelf, clock, an_hour=1)).speak("error")
    clock.passes(50)
    clock.reboot()
    clock.jump_wall(-24 * 3_600_000)
    limits = await begin(shelf, clock, an_hour=1)
    clock.passes(50)
    assert limits.may_speak() == ENOUGH


async def test_no_limit_is_no_limit(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, an_hour=None, dollars=None)
    for _ in range(100):
        assert (await limits.speak("error")).may
    assert await limits.reserve(10**12)
    assert limits.spent() == Spent(10**12, None)


async def test_what_cannot_be_written_down_is_not_said_and_not_used_up(
    shelf: Shelf, clock: Time
) -> None:
    limits = await begin(shelf, clock, an_hour=1, dollars=1.0)
    shelf.broken = True
    for _ in range(3):
        assert await limits.speak("error") == Verdict(False, "not kept")
        with pytest.raises(NotKept):
            await limits.reserve(1_000_000)
    assert limits.spent().micros == 0
    shelf.broken = False
    assert (await limits.speak("error")).may
    assert await limits.reserve(1_000_000)


# -- spending ---------------------------------------------------------------


async def test_no_request_can_go_beyond_the_limit(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, dollars=1.0)
    assert await limits.reserve(600_000)
    assert not await limits.reserve(600_000)
    await limits.settle(600_000, 50_000)
    assert limits.spent() == Spent(50_000, 1_000_000)
    assert await limits.reserve(600_000)


async def test_what_was_under_way_when_the_power_went_counts_in_full(
    shelf: Shelf, clock: Time
) -> None:
    await (await begin(shelf, clock, dollars=1.0)).reserve(600_000)
    clock.reboot()
    assert (await begin(shelf, clock, dollars=1.0)).spent().micros == 600_000


async def test_a_cost_above_what_was_expected_counts_too(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, dollars=1.0)
    await limits.reserve(100_000)
    await limits.settle(100_000, 1_200_000)
    assert limits.spent().micros == 1_200_000
    assert not await limits.reserve(1)


async def test_midnight_fills_nothing_up_and_24_hours_do(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, dollars=1.0)
    await limits.reserve(1_000_000)
    clock.passes(12 * 60)
    assert not await limits.reserve(1)
    clock.passes(12 * 60 + 30)
    assert limits.spent().micros == 0
    assert await limits.reserve(1_000_000)


async def test_a_limit_can_be_changed_at_any_time(shelf: Shelf, clock: Time) -> None:
    limits = await begin(shelf, clock, dollars=1.0)
    await limits.reserve(900_000)
    limits.set_limits(an_hour=1, micros=500_000)
    assert not await limits.reserve(1)
    limits.set_limits(an_hour=1, micros=1_000_000)
    assert await limits.reserve(100_000)


# -- the ledger of older versions --------------------------------------------


@pytest.mark.parametrize("wrapped", [True, False])
async def test_an_update_does_not_forget_what_was_spent_today(
    shelf: Shelf, clock: Time, tmp_path: Path, wrapped: bool
) -> None:
    today = datetime.fromtimestamp(clock.unix_ms() / 1000).date().isoformat()
    days = {today: {"total_usd": 1.2}, "2026-12-01": {"total_usd": 9.0}}
    ledger = tmp_path / "cost_ledger.json"
    ledger.write_text(json.dumps({"schema_version": 1, "days": days} if wrapped else days))
    limits = await begin(shelf, clock, older=ledger)
    assert limits.spent().micros == 1_200_000
    assert not ledger.exists()
    assert (await begin(shelf, clock, older=ledger)).spent().micros == 1_200_000


@pytest.mark.parametrize("text", ["", "[]", '{"days": 3}', "{", '{"days": {}}'])
async def test_a_ledger_that_makes_no_sense_has_nothing_in_it(
    shelf: Shelf, clock: Time, tmp_path: Path, text: str
) -> None:
    ledger = tmp_path / "cost_ledger.json"
    ledger.write_text(text)
    assert (await begin(shelf, clock, older=ledger)).spent().micros == 0
