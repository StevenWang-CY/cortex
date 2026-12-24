"""The link of one Mac: what it keeps and opens, in which order, and what a crash leaves behind."""

from __future__ import annotations

import asyncio
import json
import signal
import sqlite3
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.ports.spending import NotKept, Spending, Spent, Verdict
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link.account import MOST_FOR_ONE_REQUEST
from cortex.link.connection import CLOCK_WAS_SET, Line, Unreached, dial
from cortex.link.driver import PauseOver
from cortex.link.envelope import Identity
from cortex.link.letting_in import NotLetIn
from cortex.link.meeting import Arrival
from cortex.link.outcome import Changed, FloorMoved, Outcome
from cortex.link.service import Ended
from cortex.link.shared import INTERRUPTIONS, MONEY, MacInfo, Pause, Shared
from cortex.storage.database import StorageError
from cortex.storage.link_store import LinkStore
from cortex.tests.link.driver import until
from cortex.tests.support.linked import LinkedMac, Patient, Soon, let_in, says_yes, two_linked

ENOUGH = Verdict(False, "enough")
HOUR_AND_A_BIT = 62 * 60.0
"""Seconds. The window is a little longer than an hour, because clocks differ."""


@pytest.fixture
async def mac(tmp_path: Path) -> AsyncIterator[LinkedMac]:
    mac = await LinkedMac(tmp_path).begins()
    yield mac
    await mac.dies()


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The address of one that runs beside all tests here."""

    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture
async def own(tmp_path: Path) -> AsyncIterator[Patient]:
    """A relay for a test that wants to stop it."""

    folder = tmp_path / "relay"
    folder.mkdir()
    program = Patient(folder)
    await program.start()
    yield program
    program.end(signal.SIGKILL)


# -- one Mac ------------------------------------------------------------------


async def test_a_mac_by_itself_opens_nothing(tmp_path: Path) -> None:
    mac = LinkedMac(tmp_path)
    mac.idle = 0.0
    before = asyncio.all_tasks()
    await mac.begins()
    assert mac.was_new
    assert (await mac.link.limits.speak()).may
    assert mac.pocket.asked == 0
    assert not list(mac.folder.glob("linked*"))
    # One task waits for a link, and one for news that nobody has. No timer runs.
    assert len(asyncio.all_tasks() - before) <= 3
    assert not mac.link.belongs and not mac.link.others() and not mac.link.known()
    [only] = mac.link.status().macs
    assert only.here and mac.link.status().trouble is None
    await mac.dies()


def test_the_cryptography_waits_for_a_link() -> None:
    import subprocess

    code = (
        "import sys, cortex.link.service\n"
        "print(*sorted({'cryptography', 'truststore', 'keyring'} & set(sys.modules)))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == [], done.stderr


async def test_it_stands_behind_the_port(mac: LinkedMac) -> None:
    limits: Spending = mac.link.limits
    assert limits.may_speak() == Verdict(True)


async def test_nothing_may_be_used_before_the_limits_are_known(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=0, micros=0)
    assert mac.link.limits.may_speak() == ENOUGH
    assert not await mac.link.limits.reserve(1)


async def test_so_often_in_any_hour_and_not_more(mac: LinkedMac) -> None:
    assert await mac.link.limits.speak() == Verdict(True)
    mac.clock.passes(50 * 60)
    assert await mac.link.limits.speak() == Verdict(True)
    assert (mac.link.limits.may_speak(), await mac.link.limits.speak()) == (ENOUGH, ENOUGH)
    mac.clock.passes(12 * 60)
    assert await mac.link.limits.speak() == Verdict(True)
    assert mac.link.limits.may_speak() == ENOUGH


async def test_asking_takes_nothing(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=None)
    for _ in range(5):
        assert mac.link.limits.may_speak().may
    assert (await mac.link.limits.speak()).may


async def test_a_restart_fills_nothing_up(mac: LinkedMac) -> None:
    mac.an_hour = 1
    mac.link.limits.choose(an_hour=1, micros=None)
    await mac.link.limits.speak()
    mac.clock.jump_wall(5 * 3_600_000)
    await mac.begins_again()
    assert not mac.was_new and mac.link.limits.may_speak() == ENOUGH
    mac.clock.passes(HOUR_AND_A_BIT)
    assert mac.link.limits.may_speak().may


async def test_sleep_counts(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=None)
    await mac.link.limits.speak()
    mac.clock.sleep(round(HOUR_AND_A_BIT * 1000))
    assert mac.link.limits.may_speak().may


async def test_while_the_mac_is_off_the_clock_on_the_wall_goes_on(mac: LinkedMac) -> None:
    mac.an_hour = 1
    mac.link.limits.choose(an_hour=1, micros=None)
    await mac.link.limits.speak()
    mac.clock.reboot()
    mac.clock.jump_wall(30 * 60_000)
    await mac.begins_again()
    assert mac.link.limits.may_speak() == ENOUGH
    mac.clock.passes(HOUR_AND_A_BIT - 30 * 60)
    assert mac.link.limits.may_speak().may


async def test_if_nobody_can_tell_how_long_it_was_off_all_counts_as_used_just_now(
    mac: LinkedMac,
) -> None:
    mac.an_hour = 1
    mac.link.limits.choose(an_hour=1, micros=None)
    await mac.link.limits.speak()
    mac.clock.passes(50 * 60)
    mac.clock.reboot()
    mac.clock.jump_wall(-24 * 3_600_000)
    await mac.begins_again()
    mac.clock.passes(50 * 60)
    assert mac.link.limits.may_speak() == ENOUGH


async def test_a_record_that_is_damaged_counts_as_all_used(mac: LinkedMac) -> None:
    await mac.link.limits.speak()
    await mac.database.transaction(
        lambda c: c.execute("UPDATE link_kept SET value_json='{}' WHERE name='purses'")
    )
    await mac.begins_again()
    assert not mac.was_new and mac.link.limits.may_speak() == ENOUGH
    assert not await mac.link.limits.reserve(1)
    mac.clock.passes(HOUR_AND_A_BIT)
    assert mac.link.limits.may_speak().may


async def test_no_limit_is_no_limit(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=None, micros=None)
    for _ in range(100):
        assert (await mac.link.limits.speak()).may
    assert await mac.link.limits.reserve(10**12)
    assert mac.link.limits.spent() == Spent(10**12, None)


async def test_no_request_can_go_beyond_the_limit(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    assert await mac.link.limits.reserve(600_000)
    assert not await mac.link.limits.reserve(600_000)
    await mac.link.limits.settle(600_000, 50_000)
    assert mac.link.limits.spent() == Spent(50_000, 1_000_000)
    assert await mac.link.limits.reserve(600_000)


async def test_whether_a_request_fits_is_what_would_be_said_to_it(mac: LinkedMac) -> None:
    for limit in (0, 1_000_000, None):
        mac.link.limits.choose(an_hour=1, micros=limit)
        for micros in (1, 400_000, 400_001, 1_000_001):
            fits, before = mac.link.limits.fits(micros), mac.link.limits.spent().micros
            assert fits.why == ("" if fits.may else "enough")
            assert await mac.link.limits.reserve(micros) is fits.may, "to ask takes nothing"
            await mac.link.limits.settle(micros if fits.may else 0, 0)
            assert mac.link.limits.spent().micros == before
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    assert await mac.link.limits.reserve(600_000)
    assert mac.link.limits.fits(400_000).may and not mac.link.limits.fits(400_001).may


async def test_what_was_under_way_when_the_power_went_counts_in_full(mac: LinkedMac) -> None:
    await mac.link.limits.reserve(600_000)
    mac.clock.reboot()
    await mac.begins_again()
    assert mac.link.limits.spent().micros == 600_000


async def test_a_cost_above_what_was_expected_counts_too(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    await mac.link.limits.reserve(100_000)
    await mac.link.limits.settle(100_000, 1_200_000)
    assert mac.link.limits.spent().micros == 1_200_000
    assert not await mac.link.limits.reserve(1)


async def test_midnight_fills_nothing_up_and_24_hours_do(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    await mac.link.limits.reserve(1_000_000)
    mac.clock.passes(12 * 3600)
    assert not await mac.link.limits.reserve(1)
    mac.clock.passes(12.5 * 3600)
    assert mac.link.limits.spent().micros == 0
    assert await mac.link.limits.reserve(1_000_000)


async def test_a_limit_can_be_changed_at_any_time(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    await mac.link.limits.reserve(900_000)
    mac.link.limits.choose(an_hour=1, micros=500_000)
    assert not await mac.link.limits.reserve(1)
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    assert await mac.link.limits.reserve(100_000)


async def test_what_cannot_be_written_down_is_not_said_and_not_used_up(mac: LinkedMac) -> None:
    mac.link.limits.choose(an_hour=1, micros=1_000_000)
    repaired = breaks(mac)
    for _ in range(3):
        assert await mac.link.limits.speak() == Verdict(False, "not kept")
        with pytest.raises(NotKept):
            await mac.link.limits.reserve(1_000_000)
    assert mac.link.limits.spent().micros == 0
    repaired()
    assert (await mac.link.limits.speak()).may
    assert await mac.link.limits.reserve(1_000_000)


async def test_nor_is_it_in_a_link(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        await studio.is_used()
        await until(lambda: studio.link.limits.may_speak().may and in_hand(studio) > 0)
        repaired = breaks(studio)
        assert await studio.link.limits.speak() == Verdict(False, "not kept")
        await until(lambda: studio.link.is_open)
        with pytest.raises(NotKept):
            await studio.link.limits.reserve(100_000)
        repaired()
        await until(lambda: studio.is_up)
        assert studio.link.limits.spent().micros == 0 and studio.link.state.marks == {}


@pytest.mark.parametrize("comes", ["at once", "a moment later", "while the next one is built"])
async def test_a_bill_that_comes_in_while_there_is_no_node_changes_nothing_else(
    tmp_path: Path, relay: str, comes: str
) -> None:
    """The node may be gone for a moment: a write has failed, or the relay has said nonsense. What was
    used is what the last one has written down, and not what stood there when Cortex was started."""

    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.is_used()
        await until(lambda: studio.link.limits.may_speak().may and in_hand(studio) > 0)
        assert (await studio.link.limits.speak()).may
        assert await studio.link.limits.reserve(300_000)
        before, driver = used(studio), studio.link._driver
        assert driver is not None and before[MONEY][0] == 300_000 and before[INTERRUPTIONS][0] == 1
        node, build, goes_on = driver.node, driver._around.build, asyncio.Event()

        async def later() -> Any:
            await goes_on.wait()
            return await build()

        driver._around = replace(driver._around, build=later)
        async with driver._turn:
            driver._throw_away()
        if comes == "at once":
            asyncio.get_running_loop().call_later(0.01, goes_on.set)
            await studio.link.limits.settle(300_000, 250_000)
        else:
            if comes == "while the next one is built":
                await until(driver._turn.locked)
            comes_in = asyncio.create_task(studio.link.limits.settle(300_000, 250_000))
            await asyncio.sleep(0.01)
            goes_on.set()
            await comes_in
        await until(lambda: studio.link._node not in (None, node))
        after = used(studio)
        assert after[MONEY] == (250_000, *before[MONEY][1:])
        assert after[INTERRUPTIONS] == before[INTERRUPTIONS]
        kept, _ = await studio.link._store.load()
        assert sum(units for units, _ in kept["purses"][MONEY]["used"]) == 250_000
        assert studio.link.limits.spent().micros == 250_000
        await until(lambda: book.link.limits.spent().micros == 250_000)


def used(mac: LinkedMac) -> dict[str, tuple[int, int]]:
    """Of each limit how much this Mac has used, and how often it has asked for a share."""

    node, now = mac.link._node, mac.clock.continuous_ns() // 1_000_000
    assert node is not None
    return {name: (purse.recent(now), purse.number) for name, purse in node.purses.items()}


def breaks(mac: LinkedMac) -> Callable[[], None]:
    """The disk is full from here on. Returns what repairs it."""

    whole = mac.database.transaction

    async def full(*args: Any, **kwargs: Any) -> Any:
        raise StorageError("the disk is full")

    mac.database.transaction = full  # type: ignore[method-assign]

    def repaired() -> None:
        mac.database.transaction = whole  # type: ignore[method-assign]

    return repaired


# -- linking, and what two of them share ----------------------------------------


def a_minute_later(*macs: LinkedMac) -> None:
    """Whoever got nothing of a limit asks for it again."""

    for mac in macs:
        mac.clock.passes(61)
        mac.link.look_now()


def in_hand(mac: LinkedMac) -> int:
    """How much of the money this Mac may spend without asking."""

    node = mac.link._node
    assert node is not None
    return node.purses[MONEY].units


async def test_two_macs_share_one_pause_and_one_allowance(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        assert [mac.name for mac in studio.link.status().macs] == ["Mac Studio", "MacBook"]

        now = studio.clock.unix_ms()
        await studio.link.pause("p", Pause("pause", now, now + 60_000, studio.link.mac))
        await until(lambda: book.link.held() is not None)
        assert book.link.limits.may_speak() == Verdict(False, "paused")
        await book.link.resume()
        await until(lambda: studio.link.held() is None)

        await studio.is_used(12)
        await until(lambda: studio.link.limits.may_speak().may)
        assert book.link.limits.may_speak() == Verdict(False, "elsewhere")
        assert await studio.link.limits.speak() == Verdict(True)

        # Somebody walks over. What was said there counts here, too.
        await book.is_used()
        a_minute_later(studio, book)
        await until(lambda: book.link.limits.may_speak().may)
        assert studio.link.limits.may_speak() == Verdict(False, "elsewhere")
        assert (await book.link.limits.speak()).may
        assert book.link.limits.may_speak() == ENOUGH
        await until(lambda: len(studio.link.state.marks) == 2)
        marks = studio.link.state.marks
        assert {mac for mac, _ in marks} == {studio.link.mac, book.link.mac}
        assert set(marks.values()) == {"suggestion"}, "nobody hears why"


async def test_money_is_counted_on_both(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        limits = {INTERRUPTIONS: 2, MONEY: 1_000_000}
        await studio.link.limit(limits)
        await until(lambda: book.link.limits.spent().limit == 1_000_000)
        await studio.is_used(12)
        await until(lambda: in_hand(studio) > 0)
        assert await studio.link.limits.reserve(500_000)
        await studio.link.limits.settle(500_000, 450_000)
        await until(lambda: book.link.limits.spent().micros == 450_000)
        assert not await book.link.limits.reserve(500_000), "it has none of it in hand"
        await book.is_used()
        a_minute_later(studio, book)
        await until(lambda: in_hand(book) > 0)
        assert await book.link.limits.reserve(500_000)
        assert not await book.link.limits.reserve(100_000)


def test_no_request_costs_more_than_a_mac_keeps_in_hand() -> None:
    """The longest one there can be, in signs of four bytes each. None has more."""

    from typing import get_args

    from cortex.libs.config.settings import CortexConfig, LogicalModelId, ProviderId
    from cortex.libs.schemas.context import Diagnostic, EditorContext
    from cortex.services.llm_engine.cleaning import clean
    from cortex.services.llm_engine.facts import Facts
    from cortex.services.llm_engine.request import costs_at_most

    long = "\U0001f989" * 2_000
    editor = EditorContext(
        file_path="a.py", visible_range=(1, 400), symbol_at_cursor=long,
        visible_code="\n".join([long[:20]] * 400),
        diagnostics=[Diagnostic(severity="error", message=long, line=n) for n in range(2, 9)],
    )  # fmt: skip
    longest = clean(Facts(long, long, long, file="a.py", line=1), editor, code=True).words
    config = CortexConfig().llm
    most = max(
        costs_at_most(config.model_copy(update={"model_default": m, "provider": p}), longest)
        for m in get_args(LogicalModelId) for p in get_args(ProviderId)
    )  # fmt: skip
    assert len(longest) > 5_000 and 0 < most <= MOST_FOR_ONE_REQUEST


async def test_what_was_used_before_counts_in_the_link(tmp_path: Path, relay: str) -> None:
    studio, book = await LinkedMac(tmp_path, "a").begins(), await LinkedMac(tmp_path, "b").begins()
    for _ in range(2):
        assert (await studio.link.limits.speak()).may
    await studio.link.limits.reserve(300_000)
    await let_in(studio, book, relay)
    assert studio.link.limits.spent_here() == {
        (studio.link.mac, studio.clock.unix_ms() // 3_600_000): 300_000
    }
    await studio.link.limit({INTERRUPTIONS: 2, MONEY: 1_000_000})
    await until(lambda: studio.is_up and book.is_up)
    await studio.is_used()
    assert studio.link.limits.may_speak() == ENOUGH
    # And when the link is over again.
    await studio.link.leave()
    assert studio.link.limits.may_speak() == ENOUGH
    await studio.dies()
    await book.dies()


async def test_two_macs_of_one_kind_have_two_names(tmp_path: Path, relay: str) -> None:
    host = await LinkedMac(tmp_path, "MacBook Pro").begins()
    for _ in range(2):
        arrival = Arrival(Identity.create().card(), MacInfo("MacBook Pro", "MacBook Pro, Apple M4"))
        await says_yes(host, arrival, relay)
    names = [mac.name for mac in host.link.status().macs]
    assert names == ["MacBook Pro", "MacBook Pro 2", "MacBook Pro 3"]
    await host.dies()


async def test_a_ninth_mac_is_not_let_in(tmp_path: Path, relay: str) -> None:
    host = await LinkedMac(tmp_path).begins()
    for number in range(7):
        arrival = Arrival(Identity.create().card(), MacInfo(f"Mac {number}"))
        await says_yes(host, arrival, relay)
    with pytest.raises(NotLetIn, match="full"):
        await says_yes(host, Arrival(Identity.create().card(), MacInfo("One more")), relay)
    assert len(host.link.status().macs) == 8
    await host.dies()


async def test_a_yes_goes_out_although_the_relay_was_away_just_now(
    tmp_path: Path, own: Patient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody has read that, has started it again, and does not want to wait."""

    async with two_linked(tmp_path, own.address) as (studio, _):
        driver = studio.link._driver
        assert driver is not None
        monkeypatch.setattr(Soon, "next", lambda self: 3_600.0)
        own.end(signal.SIGKILL)
        await until(lambda: not studio.is_up)
        studio.link.try_again()
        await until(lambda: driver.unreached != "")
        await own.start()
        third = await LinkedMac(tmp_path, "MacBook Air").begins()
        try:
            await let_in(studio, third, own.address)
            assert len(studio.link.others()) == 2
        finally:
            await third.dies()


async def test_a_wrong_door_key_founds_nothing(tmp_path: Path, relay: str) -> None:
    mac = await LinkedMac(tmp_path).begins()
    with pytest.raises(NotLetIn, match="door key"):
        await says_yes(
            mac, Arrival(Identity.create().card(), MacInfo("B")), relay, door="a key that opens nothing"
        )
    assert not mac.link.belongs and mac.pocket.kept == {}
    assert mac.link.status().trouble is None
    assert (await mac.link.limits.speak()).may
    await mac.dies()


# -- how a link ends ---------------------------------------------------------------


async def test_a_mac_that_leaves_is_gone_for_the_other_too(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        start = studio.clock.unix_ms() - 60_000
        await studio.link.share(lambda *_: Shared(stretches={(studio.link.mac, start): start + 1}))
        await until(lambda: book.link.state.stretches)
        was = studio.link.mac
        assert await studio.link.leave()
        assert studio.pocket.kept == {} and not studio.link.belongs
        assert studio.link.status().trouble is None
        # The last one is not linked to anybody, so it goes on by itself, and nothing is lost.
        await until(lambda: book.heard(Ended))
        assert book.pocket.kept == {} and book.link.status().trouble is None
        assert book.link.known().stretches == {(was, start): start + 1}
        assert book.link.called(was) == "Mac Studio"
        assert (await book.link.limits.speak()).may
        await book.begins_again()
        assert book.link.known().stretches == {(was, start): start + 1}


async def test_whoever_leaves_was_not_unlinked_even_if_somebody_was_faster(
    tmp_path: Path, relay: str
) -> None:
    """The others have it off their list before its goodbye is there. That is as good."""

    async with two_linked(tmp_path, relay) as (studio, book):
        driver, was = studio.link._driver, studio.link.mac
        assert driver is not None and driver.node is not None
        driver.node.leave = lambda now: Outcome()  # type: ignore[method-assign]
        leaving = asyncio.create_task(studio.link.leave())
        await until(lambda: not studio.link.belongs)
        await book.link.unlink(was)
        assert await leaving and studio.pocket.kept == {}
        await until(lambda: studio.link._driver is None)
        assert studio.link.status().trouble is None


async def test_a_mac_that_was_unlinked_says_so_and_goes_on_by_itself(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.link.unlink(book.link.mac)
        await until(lambda: book.heard(Ended))
        assert book.link.status().trouble == ("unlinked", "", "")
        assert (await book.link.limits.speak()).may
        await book.begins_again()
        assert book.link.status().trouble == ("unlinked", "", "")
        book.clock.passes(8 * 24 * 3600)
        await book.begins_again()
        assert book.link.status().trouble is None, "a week later nobody needs to read that"


async def test_a_mac_that_is_away_hears_later_that_it_was_unlinked(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await book.dies()
        await until(lambda: not studio.link.status().macs[1].connected)
        await studio.link.unlink(book.link.mac)
        await until(lambda: studio.heard(Ended))
        await book.begins()
        await until(lambda: book.heard(Ended))
        assert book.link.status().trouble == ("unlinked", "", "")


async def test_whoever_leaves_without_the_relay_is_told_what_follows(
    tmp_path: Path, own: Patient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cortex.link.service.GOODBYE_WITHIN", 0.3)
    async with two_linked(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        await until(lambda: not studio.is_up)
        assert not await studio.link.leave()
        assert not studio.link.belongs and studio.pocket.kept == {}
        assert studio.link.status().trouble == ("not told", "", "")


async def test_a_mac_can_move_to_another_relay(tmp_path: Path, relay: str, own: Patient) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        start = studio.clock.unix_ms() - 60_000
        await studio.link.share(lambda *_: Shared(stretches={(studio.link.mac, start): start + 1}))
        await until(lambda: book.link.state.stretches)
        before = studio.link.mac
        await studio.link.leave()
        await let_in(book, studio, own.address)
        await until(lambda: studio.is_up and book.is_up)
        assert studio.link.relay == own.address and studio.link.mac != before
        assert book.link.known().stretches, "what it knew it still knows"


async def test_a_locked_keychain_ends_no_link_for_another_one(
    tmp_path: Path, relay: str, own: Patient
) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        before = studio.link.mac
        studio.pocket.silent = True
        with pytest.raises(KeychainSilent):
            await let_in(studio, LinkedMac(tmp_path, "MacBook Air"), own.address)
        assert studio.link.mac == before and studio.link.relay == relay
        await studio.link.share(lambda *_: Shared(marks={(before, 7): "suggestion"}))
        await until(lambda: book.link.state.marks == {(before, 7): "suggestion"})


# -- in which order ------------------------------------------------------------------


async def test_it_is_kept_then_sent_then_told(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        done: list[str] = []
        keep, say = LinkStore.keep, Line.say

        async def kept(store: LinkStore, records: Any, **more: Any) -> None:
            await keep(store, records, **more)
            done.append("kept" if store is studio.link._store and records else "")

        def said(line: Line, letter: Any) -> None:
            mine = studio.link._driver is not None and line is studio.link._driver._line
            done.append("said" if mine and letter["op"] in ("yield", "append") else "")
            say(line, letter)

        await studio.is_used()
        monkeypatch.setattr(LinkStore, "keep", kept)
        monkeypatch.setattr(Line, "say", said)
        studio.hear = lambda news: done.append("told" if news == FloorMoved(None) else "")
        now = studio.clock.unix_ms()
        await studio.link.pause("p", Pause("pause", now, None, studio.link.mac))
        await until(lambda: "told" in done)
        order = [step for step in done if step]
        assert order[:2] == ["kept", "said"] and order.index("told") > order.index("said")


async def test_after_a_write_that_failed_it_goes_on_from_the_disk(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        node = studio.link._node
        repaired = breaks(studio)
        with pytest.raises(StorageError):
            await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 1): "suggestion"}))
        assert studio.link._node is not node, "it knew more than the disk"
        assert not (await studio.link.limits.speak()).may, "nobody could write that down"
        repaired()
        await until(lambda: studio.is_up)
        assert studio.link._node not in (None, node) and not studio.link.state.marks
        await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 2): "suggestion"}))
        await until(lambda: set(book.link.state.marks) == {(studio.link.mac, 2)})


async def test_a_press_that_is_cut_off_has_happened_all_the_same(tmp_path: Path, relay: str) -> None:
    """Whoever has asked over HTTP may hang up. The database ends what it has begun, so what is on the
    disk then has to be told, too."""

    async with two_linked(tmp_path, relay) as (studio, book):
        said, keep = (studio.link.mac, studio.clock.unix_ms()), studio.link._store.keep
        writing = asyncio.Event()

        async def noted(records: Any, **more: Any) -> None:
            writing.set()
            await keep(records, **more)

        studio.link._store.keep = noted  # type: ignore[method-assign]
        press = asyncio.create_task(studio.link.share(lambda *_: Shared(marks={said: "suggestion"})))
        await writing.wait()
        press.cancel()
        with pytest.raises(asyncio.CancelledError):
            await press
        assert said in studio.link.state.marks
        await until(lambda: said in book.link.state.marks and not studio.link.status().unsent)


async def test_whoever_hears_of_something_may_do_something_at_once(tmp_path: Path, relay: str) -> None:
    """The news come from a task of their own, so nobody waits for themselves."""

    async with two_linked(tmp_path, relay) as (studio, book):
        answered = asyncio.Event()

        async def answer(news: Any) -> None:
            if isinstance(news, Changed) and news.change.marks:
                await book.link.share(lambda *_: Shared(marks={(book.link.mac, 7): "suggestion"}))
                answered.set()

        book.link._hear = answer
        await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 7): "suggestion"}))
        await asyncio.wait_for(answered.wait(), 5)
        await until(lambda: len(studio.link.state.marks) == 2)


# -- keys ----------------------------------------------------------------------------


async def test_a_keychain_that_does_not_answer_is_no_missing_key(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        before = dict(studio.pocket.kept)
        studio.pocket.silent = True
        await studio.begins_again()
        await until(lambda: studio.link.status().trouble == ("keychain", "", ""))
        assert [mac.name for mac in studio.link.status().macs] == ["Mac Studio", "MacBook"]
        assert studio.link.limits.may_speak() == Verdict(False, "out of touch"), "the others count, too"
        asked = studio.pocket.asked
        await looks_again(studio)
        assert studio.pocket.asked == asked, "macOS has asked them already"
        # They have typed their password. Nobody has to press anything here.
        studio.pocket.silent = False
        await looks_again(studio)
        await until(lambda: studio.is_up)
        assert studio.pocket.kept == before and studio.link.status().trouble is None


async def test_whoever_has_said_no_to_macos_is_not_asked_again_and_again(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        studio.pocket.refuses = True
        await studio.begins_again()
        await until(lambda: studio.link.status().trouble == ("keychain", "", ""))
        asked = studio.pocket.asked
        await looks_again(studio)
        assert studio.pocket.asked == asked
        studio.pocket.refuses = False
        await looks_again(studio)
        assert studio.pocket.asked == asked and not studio.link.is_open
        studio.link.try_again()
        await until(lambda: studio.is_up)


async def looks_again(mac: LinkedMac) -> None:
    """The screen goes on, a clock is set, somebody comes back."""

    for _ in range(5):
        mac.link.is_awake()
        mac.link.look_now()
        await asyncio.sleep(0.02)


async def test_a_mac_that_has_lost_its_keys_goes_on_by_itself(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        studio.pocket.kept.clear()
        await studio.begins_again()
        await until(lambda: studio.link.status().trouble == ("lost", "", ""))
        assert (await studio.link.limits.speak()).may, "nobody will ever hear of this one"
        await let_in(book, studio, relay)
        await until(lambda: studio.is_up)
        assert len(book.link.status().macs) == 3, "its old name is still in the list"


async def test_a_copy_does_not_pretend_to_be_the_other(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.dies()
        studio.computer = "the number of another computer"
        await studio.begins()
        await until(lambda: studio.link.status().trouble == ("copied", "", ""))
        await asyncio.sleep(0.1)
        assert not book.link.status().macs[1].connected
        assert (await studio.link.limits.speak()).may
        kept = dict(studio.pocket.kept)
        await let_in(book, studio, relay)
        await until(lambda: studio.is_up and studio.link.status().trouble is None)
        assert studio.pocket.kept != kept


async def test_whoever_was_put_back_from_a_backup_has_used_everything(
    tmp_path: Path, relay: str
) -> None:
    """While it is out of touch nobody could tell it what it has used since."""

    async with two_linked(tmp_path, relay) as (studio, _):
        mark = studio.folder / "linked-here"
        assert mark.exists() and mark.read_bytes() == b""
        await studio.begins_again()
        await studio.is_used()
        await until(lambda: studio.link.limits.may_speak().may)
        await studio.dies()
        mark.unlink()
        studio.idle = 300.0
        await studio.begins()
        await until(lambda: studio.is_up)
        await studio.is_used()
        a_minute_later(studio)
        await asyncio.sleep(0.1)
        assert studio.link.limits.may_speak() == ENOUGH and mark.exists()
        studio.clock.passes(HOUR_AND_A_BIT)
        studio.link.look_now()
        await until(lambda: studio.link.limits.may_speak().may)


async def test_records_that_were_damaged_are_not_guessed_at(tmp_path: Path, relay: str) -> None:
    """Whichever it is. Of some of them nobody would notice that they are missing."""

    async with two_linked(tmp_path, relay) as (studio, _):
        rows = await studio.database.read(
            lambda c: c.execute("SELECT name, value_json, value_sha256 FROM link_kept").fetchall()
        )
        names = [name for name, _, _ in rows]
        assert {name.partition("/")[0] for name in names} >= {"service", "roster", "entry", "clock"}

        async def begins_with(damaged: str) -> None:
            def put_back(connection: sqlite3.Connection) -> None:
                connection.execute("DELETE FROM link_kept")
                connection.executemany("INSERT INTO link_kept VALUES (?, ?, ?)", [
                    (name, "[]" if name == damaged else value, digest) for name, value, digest in rows
                ])

            await studio.database.transaction(put_back)
            await studio.begins_again()

        studio.an_hour = None
        for name in names:
            await begins_with(name)
            await until(lambda: studio.link.status().trouble == ("lost", "", ""))
            assert not studio.is_up and (await studio.link.limits.speak()).may
        await begins_with("")
        await until(lambda: studio.is_up)


async def test_another_door_key(tmp_path: Path, own: Patient) -> None:
    async with two_linked(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        own.door = "another key, also for this test"
        await own.start()
        await until(lambda: studio.link.status().trouble == ("door key", "", ""))
        await studio.link.use_door_key("another key, also for this test")
        await until(lambda: studio.is_up)
        await studio.begins_again()
        await until(lambda: studio.is_up)


# -- sleep, clocks, and who is there -------------------------------------------------


async def test_a_mac_that_has_slept_is_quiet_before_it_reads_anything(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.is_used()
        await until(lambda: studio.link.limits.may_speak().may)
        studio.news.clear()
        studio.clock.sleep(10 * 60_000)
        assert not studio.link.limits.may_speak().may, "the grant has run out, whoever looks"
        # The first thing it hears after waking is that it may not speak any more.
        await book.link.share(lambda *_: Shared(marks={(book.link.mac, 1): "suggestion"}))
        await until(lambda: studio.heard(Changed))
        assert isinstance(studio.news[0], FloorMoved) and studio.news[0].holder is None
        assert studio.news.index(studio.heard(Changed)[0]) > 0


async def test_what_it_still_shows_after_sleep_has_gone_before_a_letter_is_read(
    tmp_path: Path, relay: str
) -> None:
    """The other Mac may have said something meanwhile, and nobody is to see both."""

    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.is_used()
        driver, did = studio.link._driver, []
        assert driver is not None
        read = driver._read

        async def hears(news: Any) -> None:
            if news == FloorMoved(None):
                await asyncio.sleep(0.05)
                did.append("the card has gone")

        async def reads(letter: dict[str, Any]) -> bool:
            did.append("reads")
            return await read(letter)

        studio.link._hear = hears
        driver._read = reads  # type: ignore[method-assign]
        studio.clock.sleep(10 * 60_000)
        await book.link.share(lambda *_: Shared(marks={(book.link.mac, 8): "suggestion"}))
        await until(lambda: "reads" in did)
        assert did[0] == "the card has gone"


async def test_it_dials_anew_after_sleep(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None
        line = driver._line
        studio.clock.sleep(10 * 60_000)
        studio.link.is_awake()
        await until(lambda: studio.is_up and driver._line is not line)


async def test_falling_asleep_hands_the_floor_over_at_once(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.is_used()
        book.idle = 5.0
        await studio.link.falls_asleep()
        assert not studio.link.limits.may_speak().may
        book.link.look_now()
        await until(lambda: book.speaks, within=5)
        # It may take macOS half a minute, and somebody may look meanwhile.
        studio.link.look_now()
        await asyncio.sleep(0.1)
        assert book.speaks and not studio.speaks


async def test_macos_goes_on_with_it_once_the_floor_has_really_gone_out(
    tmp_path: Path, relay: str
) -> None:
    """After that nothing leaves this Mac any more, maybe until the morning."""

    async with two_linked(tmp_path, relay) as (studio, _):
        await studio.is_used()
        assert studio.link._driver is not None and studio.link._driver._line is not None
        connection, sent = studio.link._driver._line._connection, []
        send = connection.send

        async def slowly(text: str) -> None:
            await asyncio.sleep(0.05)
            await send(text)
            sent.append(json.loads(text)["op"])

        connection.send = slowly  # type: ignore[method-assign, assignment]
        await studio.link.falls_asleep()
        assert "yield" in sent


async def test_whoever_wakes_does_not_wait_for_a_try_from_before(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody answers it any more. It would take a quarter of a minute until that is certain."""

    async with two_linked(tmp_path, relay) as (studio, _):
        driver, tried = studio.link._driver, 0

        async def dials(*where: Any, **how: Any) -> Any:
            nonlocal tried
            tried += 1
            if tried == 1:
                await asyncio.sleep(3_600)
            return await dial(*where, **how)

        monkeypatch.setattr("cortex.link.driver.dial", dials)
        assert driver is not None and driver._line is not None
        driver._line.cut()
        await until(lambda: tried == 1)
        studio.link.is_awake()
        await until(lambda: studio.is_up)


async def test_a_connection_that_comes_when_the_link_is_over_is_ended(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever leaves a link holds the turn, and a new connection waits for that just then."""

    async with two_linked(tmp_path, relay) as (studio, _):
        driver, made = studio.link._driver, list[Line]()
        assert driver is not None and driver._line is not None

        async def dials(*where: Any, **how: Any) -> Line:
            made.append(await dial(*where, **how))
            await driver._turn.acquire()
            return made[-1]

        monkeypatch.setattr("cortex.link.driver.dial", dials)
        driver._line.cut()
        await until(lambda: made and driver._turn.locked())
        driver.stop()
        await asyncio.sleep(0.01)
        driver._turn.release()
        await until(made[0]._writing.done)
        assert made[0]._connection.state.name == "CLOSED"


async def test_a_connection_that_the_relay_has_closed_is_let_go_also_if_the_link_ends_just_then(
    tmp_path: Path, relay: str
) -> None:
    """That is so for the last Mac in a link. Whoever ends that one holds the turn."""

    async with two_linked(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None and (line := driver._line) is not None
        async with driver._turn:
            await line._connection.close()
            await asyncio.sleep(0.01)
            driver.stop()
            await asyncio.sleep(0.01)
        await until(line._writing.done)


async def test_no_connection_is_left_behind_whenever_the_link_ends(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the very moment in which it is there, and at any of the next steps."""

    async with two_linked(tmp_path, relay) as (studio, _):
        about = studio.link._about
        assert about is not None
        for steps in range(12):
            driver, made = studio.link._driver, list[Any]()
            assert driver is not None

            async def dials(*where: Any, made: list[Any] = made, **how: Any) -> Any:
                made.append(await dial(*where, **how))
                return made[-1]

            monkeypatch.setattr("cortex.link.driver.dial", dials)
            driver.dial_now()
            if driver._line is not None:
                driver._line.cut()
            while not made:
                await asyncio.sleep(0)
            for _ in range(steps):
                await asyncio.sleep(0)
            driver.stop()
            await until(lambda made=made: all(line._writing.done() for line in made))
            studio.link._drive(about, Shared())
            await until(lambda: studio.is_up)


@pytest.mark.to_the_moment
async def test_whoever_comes_while_a_link_is_being_left_comes_into_a_new_one(
    tmp_path: Path, relay: str
) -> None:
    """The one that is coming to an end is still connected in that moment."""

    async with two_linked(tmp_path, relay) as (studio, book):
        before, driver = studio.link._about, studio.link._driver
        assert before is not None and driver is not None
        await book.link.leave()
        while studio.link.belongs:
            await asyncio.sleep(0)
        assert driver.is_up and studio.link._about is not None, "it is just saying goodbye"
        await let_in(studio, book, relay)
        await until(lambda: studio.is_up and book.is_up and len(studio.link.others()) == 1)
        assert studio.link._about.space != before.space


async def test_whoever_quits_in_the_middle_of_leaving_leaves_no_keys(tmp_path: Path, relay: str) -> None:
    """The page says already that this Mac is by itself."""

    async with two_linked(tmp_path, relay) as (studio, book):
        forget = studio.pocket.forget

        def slowly(name: str) -> None:
            time.sleep(0.1)
            forget(name)

        studio.pocket.forget = slowly  # type: ignore[method-assign]
        await studio.link.unlink(book.link.mac)
        await until(lambda: len(studio.link.status().macs) == 1)
        await studio.ends()
        assert studio.pocket.kept == {}


async def test_a_locked_mac_steps_back_and_asks_again_when_somebody_is_back(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        await studio.is_used()
        studio.idle = None
        studio.link.look_now()
        await until(lambda: not studio.speaks)
        studio.clock.passes(30)
        await studio.is_used()


async def test_a_screen_that_goes_on_is_nobody_yet(tmp_path: Path, relay: str) -> None:
    """It is on, and asks for a password. Whoever is really there has unlocked it."""

    async with two_linked(tmp_path, relay) as (studio, _):
        await studio.is_used()
        studio.idle = None
        studio.link.look_now()
        await until(lambda: not studio.speaks)
        studio.clock.passes(12)
        studio.link.is_awake()
        await asyncio.sleep(0.2)
        assert not studio.speaks and not studio.link.limits.may_speak().may
        studio.idle = 0.0
        studio.link.is_awake()
        await until(lambda: studio.speaks, within=5)


async def test_while_it_is_paused_nobody_asks_whether_somebody_is_there(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver, asked = studio.link._driver, []
        assert driver is not None

        def idle() -> float:
            asked.append(studio.paused)
            return 300.0

        driver._around = replace(driver._around, idle=idle)
        for studio.paused in (False, True, True, False):
            await driver._look()
        assert asked == [False, False]


async def test_a_clock_that_was_set_is_written_down_at_once(tmp_path: Path, relay: str) -> None:
    """A second later this Mac may be switched off, and then nothing else would tell."""

    async with two_linked(tmp_path, relay) as (studio, _):
        studio.clock.jump_wall(-3 * 3_600_000)
        studio.link.look_now()

        async def wall() -> int:
            kept, _ = await studio.link._store.load()
            return int(kept["purses"]["wall"])

        for _ in range(100):
            if await wall() == studio.clock.unix_ms():
                break
            await asyncio.sleep(0.02)
        assert await wall() == studio.clock.unix_ms()


async def test_another_network_is_another_connection(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None
        line = driver._line
        monkeypatch.setattr("cortex.link.driver.is_here", lambda relay: False)
        monkeypatch.setattr("cortex.link.driver.way_out", lambda: "192.0.2.7")
        studio.link.look_now()
        await until(lambda: studio.is_up and driver._line is not line)


async def test_a_pause_ends_in_the_moment_in_which_it_is_over(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        now = studio.clock.unix_ms()
        await studio.link.pause("p", Pause("pause", now, now + 300, studio.link.mac))
        assert studio.link.held() is not None
        studio.clock.passes(0.4)
        assert studio.link.held() is None


async def test_the_end_of_a_pause_is_told_in_that_moment(
    tmp_path: Path, own: Patient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody writes anything then. And word of it took a moment, so on the other Mac it is over
    a moment later than its clock says."""

    looks: list[float] = []

    def no_other_look(every: float, now: float) -> float:
        looks.append(now)
        return now + 3_600

    async def looks_now() -> None:
        looks.clear()
        book.link.look_now()
        await until(lambda: looks)
        await asyncio.sleep(0.05)  # If the floor has moved, another look follows at once.

    own.passes(-2)
    async with two_linked(tmp_path, own.address) as (studio, book):
        monkeypatch.setattr("cortex.link.driver.next_look", no_other_look)
        await book.is_used()
        now = studio.clock.unix_ms()
        book.clock.passes((now - book.clock.unix_ms()) / 1_000 + 0.2)
        await studio.link.pause("p", Pause("pause", now, now + 15_000, studio.link.mac))
        await until(lambda: book.link.held() is not None and not book.speaks)
        book.clock.passes(14.9)
        await looks_now()
        assert book.clock.unix_ms() == now + 15_100 and book.link.held() is not None
        assert not book.heard(PauseOver)
        book.clock.passes(0.1)
        await until(lambda: book.heard(PauseOver) and book.speaks, within=5)
        assert book.link.held() is None


# -- a relay that is not there, and one that says nonsense -----------------------------


async def test_it_comes_back_when_the_relay_does(tmp_path: Path, own: Patient) -> None:
    async with two_linked(tmp_path, own.address) as (studio, book):
        own.end(signal.SIGKILL)
        await until(lambda: not studio.is_up and not book.is_up)
        status = studio.link.status()
        assert status.since == studio.clock.unix_ms() and status.trouble is None
        await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 3): "suggestion"}))
        assert studio.link.status().unsent == 1
        await studio.begins_again()
        await until(lambda: studio.link.status().unsent == 1)
        await own.start()
        await until(lambda: book.link.state.marks == {(studio.link.mac, 3): "suggestion"})
        await until(lambda: studio.link.status().unsent == 0)


class Over:
    """A connection to a relay that says at once that its clock was set."""

    goodbye = CLOCK_WAS_SET

    async def hear(self) -> None:
        return None

    async def end(self) -> None:
        return None


async def test_a_relay_whose_clock_was_set_is_back_already_but_not_again_and_again(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver, did = studio.link._driver, []

        async def dials(*where: Any, **how: Any) -> Any:
            did.append("dials")
            return Over() if did.count("dials") < 5 else await dial(*where, **how)

        def waits(self: Soon) -> float:
            did.append("waits")
            return 0.01

        monkeypatch.setattr("cortex.link.driver.dial", dials)
        monkeypatch.setattr(Soon, "next", waits)
        assert driver is not None and driver._line is not None
        driver._line.cut()
        await until(lambda: did.count("dials") == 5 and studio.is_up)
        assert did == ["waits", *["dials", "dials", "waits"] * 2, "dials"]


async def test_what_was_in_the_way_last_time_is_not_said_for_ever(tmp_path: Path, own: Patient) -> None:
    async with two_linked(tmp_path, own.address) as (studio, _):
        def dials_anew() -> None:
            assert studio.link._driver is not None and studio.link._driver._line is not None
            studio.link._driver._line.cut()

        ahead = 2 * 3_600
        studio.clock.passes(ahead)
        dials_anew()
        await until(lambda: studio.link.status().trouble is not None)
        trouble = studio.link.status().trouble
        assert trouble is not None and trouble[0] == "clocks disagree"
        assert abs(int(trouble[2]) - ahead * 1_000) < 30_000
        own.passes(ahead)
        dials_anew()
        await until(lambda: studio.is_up and studio.link.status().trouble is None)


async def test_what_no_relay_would_write_costs_a_connection_and_nothing_else(
    tmp_path: Path, relay: str
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None and driver._line is not None
        node = driver.node
        assert not await driver._read({"op": "floor", "token": "not a number"})
        assert driver.node is not node
        await until(lambda: studio.is_up)


@pytest.mark.parametrize("why", ["a letter that is none", "a write that failed"])
async def test_whoever_has_to_begin_anew_does_not_go_on_speaking(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """The next node has not been given the right to speak, and does not know when that is over. So a
    card that is on the screen goes now, or it would stay while another Mac speaks."""

    async with two_linked(tmp_path, relay) as (studio, _):
        await studio.is_used()
        driver = studio.link._driver
        assert driver is not None and studio.link.speaks

        async def nowhere(*where: Any, **how: Any) -> Any:
            raise Unreached("no network")

        monkeypatch.setattr("cortex.link.driver.dial", nowhere)
        await until(lambda: FloorMoved(studio.link.mac) in studio.news)
        studio.news.clear()
        if why == "a letter that is none":
            assert not await driver._read({"op": "floor", "token": "nonsense"})
        else:
            repaired = breaks(studio)
            with pytest.raises(StorageError):
                await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 1): "suggestion"}))
            repaired()
        await until(lambda: studio.link.is_open)
        assert not studio.link.limits.may_speak().may
        assert studio.heard(FloorMoved) == [FloorMoved(None)]


async def test_a_mistake_nobody_expected_costs_a_connection_and_nothing_else(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None and driver._line is not None
        tried = 0

        async def stumbles(*where: Any, **how: Any) -> Any:
            nonlocal tried
            tried += 1
            if tried < 3:
                raise AttributeError("a mistake of a library")
            return await dial(*where, **how)

        monkeypatch.setattr("cortex.link.driver.dial", stumbles)
        driver._line.cut()
        await until(lambda: tried >= 3 and studio.is_up)


async def test_whoever_closes_has_said_everything(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, book):
        await studio.is_used()
        await studio.link.share(lambda *_: Shared(marks={(studio.link.mac, 4): "suggestion"}))
        began = asyncio.get_running_loop().time()
        await studio.ends()
        assert asyncio.get_running_loop().time() - began < 1.5
        await until(lambda: book.link.state.marks == {(studio.link.mac, 4): "suggestion"})
        book.idle = 0.0
        book.link.look_now()
        await until(lambda: book.speaks, within=5)


async def test_whoever_closes_waits_for_the_relay_but_not_for_long(tmp_path: Path, own: Patient) -> None:
    async with two_linked(tmp_path, own.address) as (studio, _):
        link, clock = studio.link, asyncio.get_running_loop().time
        with own.stands_still():
            await link.share(lambda *_: Shared(marks={(link.mac, 5): "suggestion"}))
            closes = asyncio.create_task(link.close())
            await asyncio.sleep(0.2)
            assert not closes.done()
        await closes
        assert link.status().unsent == 0
        with own.stands_still():
            await link.share(lambda *_: Shared(marks={(link.mac, 6): "suggestion"}))
            began = clock()
            await link.close()
            assert 0.8 < clock() - began < 2 and link.status().unsent == 1


async def test_a_link_can_be_forbidden_in_the_configuration(tmp_path: Path, relay: str) -> None:
    async with two_linked(tmp_path, relay) as (studio, _):
        studio.enabled = False
        await studio.begins_again()
        assert not studio.link.belongs and studio.link.status().trouble == ("switched off", "", "")
        assert (await studio.link.limits.speak()).may
        studio.enabled = True
        await studio.begins_again()
        await until(lambda: studio.is_up)
