"""So many suggestions an hour, on all Macs of a person together: for every small number, for two
Macs and for eight, and also when none of them can reach the others."""

from __future__ import annotations

import signal
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path

import pytest

from cortex.libs.ports.spending import Verdict
from cortex.link.service import MOST_FOR_ONE_REQUEST
from cortex.tests.link.driver import until
from cortex.tests.support.linked import AtWork, LinkedMac, Patient, linked

A_MINUTE = 61.0
"""Seconds. Whoever has got less than it wanted asks for the rest a minute later."""
MANY = [2, 3, 8]
CAPS = [1, 2, 3]
AN_HOUR = 62 * 60.0
"""Seconds. The window is a little longer than an hour, because clocks differ."""


@pytest.fixture
async def relay(tmp_path: Path) -> AsyncIterator[Patient]:
    (tmp_path / "relay").mkdir()
    program = Patient(tmp_path / "relay")
    await program.start()
    yield program
    program.end(signal.SIGKILL)


class Somebody:
    """Has these Macs, and sits at one of them. Time passes for all, and for the relay."""

    def __init__(self, relay: Patient, macs: Sequence[LinkedMac]) -> None:
        self.relay, self.macs = relay, macs
        self.at_work = AtWork()
        self.at: LinkedMac | None = None

    async def works(self, seconds: float) -> None:
        self.relay.passes(seconds)
        for mac in self.macs:
            mac.clock.passes(seconds)
            mac.idle = 0.0 if mac is self.at else (mac.idle or 0.0) + seconds
            mac.link.look_now()
        # For the relay and the Macs this is a moment in which all that has to be said is said.
        before, still = None, 0
        while still < 4:
            await self.relay.has_had_a_turn()
            now = [self._stands(mac) for mac in self.macs]
            answered = not self.at_work.many and not any(waits for *_, waits in now)
            before, still = now, still + 1 if now == before and answered else 0

    def _stands(self, mac: LinkedMac) -> tuple[object, ...]:
        """Who speaks, what it may use, and whether it waits for the relay to say so."""

        node = mac.link._node
        assert node is not None
        shares = [(purse.units, purse.number) for purse in node.purses.values()]
        asks = any(purse._asked for purse in node.purses.values())
        return node.floor.holder, shares, asks and mac.is_up

    async def sits_at(self, mac: LinkedMac) -> None:
        """For two minutes. By then the shares have followed."""

        self.at = mac
        for _ in range(2):
            await self.works(A_MINUTE)

    async def hears(self) -> int:
        """How much Cortex says to them if it has a reason all the time, until it says no more."""

        assert self.at is not None
        said = silent = 0
        while silent < 2:
            may = (await self.at.link.speak("error")).may
            said, silent = said + may, 0 if may else silent + 1
            await self.works(A_MINUTE)
        return said

    async def waits_for(self, true: Callable[[], bool]) -> None:
        for _ in range(12):
            if true():
                return
            await self.works(10)
        raise AssertionError("it did not happen within two minutes")


def names(many: int) -> tuple[str, ...]:
    return tuple(f"Mac {number}" for number in range(many))


def visited(macs: Sequence[LinkedMac]) -> Sequence[LinkedMac]:
    """Nobody is at eight Macs on one day. The others are on, and listen."""

    return macs[-3:]


@pytest.mark.parametrize("cap", CAPS)
@pytest.mark.parametrize("many", MANY)
async def test_wherever_somebody_sits_there_are_so_many_an_hour(
    tmp_path: Path, relay: Patient, many: int, cap: int
) -> None:
    async with linked(tmp_path, relay.address, names(many), an_hour=cap) as macs:
        person = Somebody(relay, macs)
        heard = []
        for mac in visited(macs):
            await person.sits_at(mac)
            heard.append(await person.hears())
        assert sum(heard) == cap, f"all that is allowed, and no more: {heard}"
        await person.works(AN_HOUR)
        await person.waits_for(lambda: person.macs[-1].link.may_speak().may)
        assert await person.hears() == cap, "an hour later all of it is there again"


@pytest.mark.parametrize("cap", CAPS)
@pytest.mark.parametrize("many", MANY)
async def test_what_is_laid_by_is_not_missed_where_somebody_sits(
    tmp_path: Path, relay: Patient, many: int, cap: int
) -> None:
    """Each Mac that may speak out of reach, too, keeps something in hand for that."""

    async with linked(tmp_path, relay.address, names(many), an_hour=cap) as macs:
        for mac in macs:
            mac.link.set_manner(speaks=True, speaks_apart=True)
        person = Somebody(relay, macs)
        for mac in visited(macs):
            await person.works(AN_HOUR)
            await person.sits_at(mac)
            await person.waits_for(lambda mac=mac: mac.link.may_speak().may)
            # With two Macs there is enough for the other to lay one by as well. For a third the
            # money of a day would not do.
            others = 1 if many == 2 <= cap else 0
            assert await person.hears() == cap - others > 0
            assert await mac.link.reserve(MOST_FOR_ONE_REQUEST), "nor is the money"
            await mac.link.settle(MOST_FOR_ONE_REQUEST, 0)


@pytest.mark.parametrize("cap", CAPS)
@pytest.mark.parametrize("many", MANY)
async def test_out_of_reach_all_of_them_say_no_more_than_that(
    tmp_path: Path, relay: Patient, many: int, cap: int
) -> None:
    async with linked(tmp_path, relay.address, names(many), an_hour=cap) as macs:
        for mac in macs:
            mac.link.set_manner(speaks=True, speaks_apart=True)
        person = Somebody(relay, macs)
        for mac in visited(macs):
            await person.sits_at(mac)
        relay.end(signal.SIGKILL)
        await until(lambda: not any(mac.is_up for mac in macs))
        heard = []
        for mac in reversed(visited(macs)):
            person.at = mac
            heard.append(await person.hears())
        assert sum(heard) <= cap, heard
        assert heard[0] == 1, f"where they sat they can still be told one thing: {heard}"


async def test_what_is_left_of_the_money_nobody_can_tell_alone_for_long(
    tmp_path: Path, relay: Patient
) -> None:
    """A Mac has something in hand for the day after. Then the limit is not reached, as far as it
    knows, and still nothing fits: that is not the same, and is not said to be."""

    async with linked(tmp_path, relay.address, names(2)) as macs:
        person = Somebody(relay, macs)
        here = macs[0]
        await person.sits_at(here)
        await person.waits_for(lambda: here.link.fits(MOST_FOR_ONE_REQUEST).may)
        relay.end(signal.SIGKILL)
        await until(lambda: not here.is_up)
        assert here.link.fits(MOST_FOR_ONE_REQUEST).may
        here.clock.passes(2 * 24 * 3_600)
        assert here.link.fits(1) == Verdict(False, "out of touch")
        assert not await here.link.reserve(1)
        assert here.link.spent().micros == 0
        # At the limit nobody has to be asked.
        limit = here.link.spent().limit
        assert limit is not None and here.link.fits(limit + 1) == Verdict(False, "enough")
