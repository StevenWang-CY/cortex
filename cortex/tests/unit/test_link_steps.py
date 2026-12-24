"""Linking, moving, unlinking and leaving, cut off at every single step.

A step is whatever outlives the process or reaches somebody else: a write to the disk, a key put
into the Keychain or taken away, the mark beside the database, a letter to the relay. Before and
after each of them the process ends without a word, as after ``kill -9``. Another one then begins
with what is there, and everything has to work.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from cortex.link.connection import Line
from cortex.link.envelope import Identity
from cortex.link.meeting import Arrival
from cortex.link.shared import MacInfo
from cortex.link.vault import Keys
from cortex.tests.link.driver import DOOR_KEY, until
from cortex.tests.support.linked import LinkedMac, Patient, let_in

AT_ONCE = 12
"""So many of these stories are told beside each other. None of them knows of the others."""


class Dead(BaseException):
    """This process is no more."""


class Fuse:
    """Ends the process at a certain step."""

    def __init__(self, at: int) -> None:
        self.at = at
        self.steps: list[str] = []
        self.blown = asyncio.Event()

    def step(self, what: str) -> None:
        if self.blown.is_set():
            raise Dead
        self.steps.append(what)
        if len(self.steps) > self.at:
            self.blown.set()
            raise Dead

    def around(self, owner: Any, name: str) -> None:
        """Every call of this is two steps: it may end before anything has happened, or after."""

        work = getattr(owner, name)

        def called(*args: Any, **kwargs: Any) -> Any:
            self.step(f"before {name}")
            done = work(*args, **kwargs)
            self.step(f"after {name}")
            return done

        async def awaited(*args: Any, **kwargs: Any) -> Any:
            self.step(f"before {name}")
            done = await work(*args, **kwargs)
            self.step(f"after {name}")
            return done

        setattr(owner, name, awaited if asyncio.iscoroutinefunction(work) else called)


_burning: list[tuple[LinkedMac, Fuse]] = []


@pytest.fixture(autouse=True)
def every_letter_is_a_step(monkeypatch: pytest.MonkeyPatch) -> None:
    say = Line.say

    def said(line: Line, letter: Any) -> None:
        for mac, fuse in _burning:
            if mac.link._driver is not None and line is mac.link._driver._line:
                fuse.step(f"say {letter['op']}")
        say(line, letter)

    monkeypatch.setattr(Line, "say", said)


async def cut_off(mac: LinkedMac, at: int, deed: Callable[[], Awaitable[object]]) -> list[str]:
    """Do it, and end the process at this step, or when it is done. Returns the steps until then."""

    fuse = Fuse(at)
    fuse.around(mac.link._store, "keep")
    fuse.around(mac.link._store, "begin_anew")
    fuse.around(mac.link._mark, "set")
    fuse.around(mac.link._mark, "remove")
    for name in ("keep", "keep_door", "forget"):
        fuse.around(mac.link._vault, name)
    _burning.append((mac, fuse))
    doing = asyncio.ensure_future(deed())
    burning = asyncio.create_task(fuse.blown.wait())
    try:
        async with asyncio.timeout(20):
            await asyncio.wait({doing, burning}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        _burning.remove((mac, fuse))
        for task in (doing, burning):
            task.cancel()
        await asyncio.gather(doing, burning, return_exceptions=True)
        await mac.dies()
    return fuse.steps


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture(scope="module")
def other_relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("other-relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture(autouse=True)
def nobody_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cortex.link.service.GOODBYE_WITHIN", 0.3)
    # No power is cut here, so the disk need not empty its cache each time.
    monkeypatch.setattr("cortex.storage.database._hold_firmly", lambda connection, firmly: None)


@pytest.fixture
async def macs(tmp_path: Path) -> AsyncIterator[Callable[[str], Awaitable[LinkedMac]]]:
    """New Macs, as many as a test needs."""

    begun: list[LinkedMac] = []

    async def another(name: str) -> LinkedMac:
        mac = LinkedMac(tmp_path, f"{name} {len(begun)}")
        begun.append(mac)
        return await mac.begins()

    yield another
    for mac in begun:
        await mac.dies()


Another = Callable[[str], Awaitable[LinkedMac]]


async def is_sound(mac: LinkedMac) -> None:
    """Whatever has happened: it has keys if it is linked and none if not, it may speak for itself
    if it is alone, and nothing is wrong."""

    await until(lambda: mac.is_up if mac.link.belongs else not mac.pocket.kept)
    assert bool(mac.pocket.kept) is mac.link.belongs
    assert (mac.folder / "linked-here").exists() is mac.link.belongs
    if not mac.link.belongs:
        assert (await mac.link.speak("error")).may


async def every_step(of: Callable[[int], Awaitable[list[str]]], least: int) -> None:
    """First to the end, to see how many steps there are, and then once up to each of them."""

    steps = len(await of(1_000))
    assert steps >= least, f"only {steps} steps"
    for first in range(0, steps, AT_ONCE):
        await asyncio.gather(*(of(at) for at in range(first, min(steps, first + AT_ONCE))))


async def test_letting_another_mac_in(macs: Another, relay: str) -> None:
    async def cut_at(step: int) -> list[str]:
        host = await macs("host")
        arrival = Arrival(Identity.create().card(), MacInfo("guest"))
        steps = await cut_off(host, step, lambda: host.link.let_in(arrival, relay, DOOR_KEY))
        await host.begins()
        await is_sound(host)
        # Perhaps a Mac is in the list that never came. The next one comes in all the same.
        guest = await macs("guest")
        await let_in(host, guest, relay)
        await until(lambda: guest.is_up and guest.link.mac in host.link.others())
        for name in host.link.others() - {guest.link.mac}:
            await host.link.unlink(name)
        await until(lambda: host.link.others() == {guest.link.mac})
        await host.dies()
        await guest.dies()
        return steps

    await every_step(cut_at, least=12)


async def test_coming_in(macs: Another, relay: str) -> None:
    async def cut_at(step: int) -> list[str]:
        host, guest = await macs("host"), await macs("guest")
        identity = Identity.create()
        arrival = Arrival(identity.card(), MacInfo("guest"))
        admission = await host.link.let_in(arrival, relay, DOOR_KEY)
        keys = Keys(identity, admission.keyring)
        steps = await cut_off(guest, step, lambda: guest.link.join(admission, keys))
        await guest.begins()
        await is_sound(guest)
        if not guest.link.belongs:
            # The host has a name in its list that means nobody.
            await let_in(host, guest, relay)
        await until(lambda: guest.is_up and guest.link.mac in host.link.others())
        await host.dies()
        await guest.dies()
        return steps

    await every_step(cut_at, least=8)


async def test_leaving(macs: Another, relay: str) -> None:
    async def cut_at(step: int) -> list[str]:
        host, guest = await macs("host"), await macs("guest")
        await let_in(host, guest, relay)
        await until(lambda: guest.is_up and host.link.status().macs[1].connected)
        steps = await cut_off(guest, step, guest.link.leave)
        await guest.begins()
        if guest.link.belongs:
            # Nobody had written down yet that somebody wants it. They see that, and press again.
            await until(lambda: guest.is_up)
            await guest.link.leave()
        await until(lambda: guest.link._about is None)
        await is_sound(guest)
        # Either the other one has heard of it, or it lists a Mac that is not there any more.
        await until(lambda: not any(mac.connected for mac in host.link.status().macs[1:]))
        await host.dies()
        await guest.dies()
        return steps

    await every_step(cut_at, least=10)


async def test_unlinking_another(macs: Another, relay: str) -> None:
    async def cut_at(step: int) -> list[str]:
        host, guest = await macs("host"), await macs("guest")
        await let_in(host, guest, relay)
        await until(lambda: guest.is_up and host.link.status().macs[1].connected)
        gone = guest.link.mac
        steps = await cut_off(host, step, lambda: _unlinked(host, gone))
        await host.begins()
        await until(lambda: host.link.is_open or not host.link.belongs)
        if gone in {mac.id for mac in host.link.status().macs if not mac.unlinking}:
            # Nobody had written it down yet. The person sees that, and presses again.
            await host.link.unlink(gone)
        await until(lambda: not host.link.belongs and not guest.link.belongs)
        await is_sound(host)
        await is_sound(guest)
        await host.dies()
        await guest.dies()
        return steps

    await every_step(cut_at, least=6)


async def _unlinked(host: LinkedMac, gone: str) -> None:
    await host.link.unlink(gone)
    await until(lambda: not host.link.belongs)


async def test_moving_to_another_relay(macs: Another, relay: str, other_relay: str) -> None:
    async def cut_at(step: int) -> list[str]:
        host, old, new = await macs("host"), await macs("old"), await macs("new")
        await let_in(host, old, relay)
        await until(lambda: old.is_up and host.link.status().macs[1].connected)
        arrival = Arrival(Identity.create().card(), MacInfo("new"))
        steps = await cut_off(host, step, lambda: host.link.let_in(arrival, other_relay, DOOR_KEY))
        await host.begins()
        await is_sound(host)
        await let_in(host, new, other_relay)
        await until(lambda: new.is_up and new.link.mac in host.link.others())
        assert host.link.relay == other_relay
        for mac in (host, old, new):
            await mac.dies()
        return steps

    await every_step(cut_at, least=20)
