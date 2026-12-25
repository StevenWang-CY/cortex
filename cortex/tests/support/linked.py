"""Linked Macs, each with a disk, a Keychain that is a dictionary, and somebody at it.

The service is the real one, and so are its database and its socket. A :class:`LinkedMac` has
nothing around it, and writes down whatever the service tells. A :class:`WholeMac` is the daemon
with everybody in it.
"""

from __future__ import annotations

import asyncio
import os
import random
import signal
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import fields
from pathlib import Path
from typing import Any
from weakref import WeakSet

from cortex.application.clock import FakeClock
from cortex.libs.utils.hardware import Computer
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link.connection import Patience
from cortex.link.envelope import Identity
from cortex.link.meeting import Admission, Arrival
from cortex.link.service import LinkService
from cortex.link.shared import MacInfo, Shared
from cortex.link.vault import Keys
from cortex.services import runtime_daemon
from cortex.storage.database import SQLiteDatabase
from cortex.tests.link.driver import DOOR_KEY, Program, how_things_stand, until
from cortex.tests.support import busy
from cortex.tests.support.hours import make_it_noon
from cortex.tests.support.mac import Mac

_FOR_MANY = """
import sys, time
from pathlib import Path
from cortex.link import server

later, by, looks_around = Path(sys.argv.pop(1)), Path(sys.argv.pop(1)), float(sys.argv.pop(1))

class Time:
    def __getattr__(self, name):
        return getattr(time, name)

    def time_ns(self):
        return time.time_ns() + int(later.read_text()) + int(by.read_text())

    def clock_gettime_ns(self, clock):
        return time.clock_gettime_ns(clock) + int(later.read_text())

at_the_door = server.Server._at_the_door

async def once_it_is_written(self, socket, request):
    # There is one thread for the disk, and it does one thing after the other.
    await self.on_disk(int)
    return at_the_door(self, socket, request)

server.time = Time()
server.LOOK_AROUND_S = looks_around
server.VISITS_A_MINUTE = 100_000
server.Server._at_the_door = once_it_is_written
sys.exit(server.main())
"""


class Patient(Program):
    """The real relay, for more visitors from one address than any person has Macs, and on a
    machine for which time can pass, and whose clock can be set. Whoever changes its ``door`` key has
    to start it anew."""

    door = DOOR_KEY
    looks_around = 60.0
    """Every so many seconds it sees whether somebody has set the clock."""

    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self._later = 0
        self._note, self._by = folder / "later", folder / "by"
        self.passes(0)
        self.is_set(0)

    def command(self) -> list[str]:
        python, _, _, *options = super().command()
        (self.folder / "door-key").write_text(self.door)
        notes = str(self._note), str(self._by)
        return [python, "-c", _FOR_MANY, *notes, str(self.looks_around), *options]

    def passes(self, seconds: float) -> None:
        self._later += round(seconds * 1e9)
        _write(self._note, self._later)

    def is_set(self, seconds: float) -> None:
        """The clock on the wall of its machine is ahead by so much from now on."""

        _write(self._by, round(seconds * 1e9))

    @contextmanager
    def stands_still(self) -> Iterator[None]:
        """Nobody hears anything of it meanwhile, and it loses nothing."""

        assert self._process is not None
        os.killpg(self._process.pid, signal.SIGSTOP)
        # Whoever holds the relay by a thread stays awake, in case the test is killed meanwhile.
        os.kill(self._process.pid, signal.SIGCONT)
        try:
            yield
        finally:
            os.killpg(self._process.pid, signal.SIGCONT)

    async def has_had_a_turn(self) -> None:
        """It has written down whatever came before, and has answered somebody else after that. So this
        is long enough also on a machine that has much to do. If the relay is not there any more, it
        is a short moment."""

        await asyncio.sleep(0.005)
        with suppress(OSError):
            hears, says = await asyncio.open_connection("127.0.0.1", self.port)
            try:
                says.write(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())
                await hears.read(100)
            finally:
                says.close()

    @property
    def address(self) -> str:
        """As a Mac knows it."""

        return self.url.removeprefix("ws://")


def _write(note: Path, nanoseconds: int) -> None:
    there = note.with_suffix(".new")
    there.write_text(str(nanoseconds))
    there.replace(note)


class AtWork:
    """Counts what threads are doing for this event loop, such as writing something down."""

    def __init__(self) -> None:
        self._many = 0
        loop = asyncio.get_running_loop()
        hand_over = loop.run_in_executor

        def counted(thread: Any, work: Any, *about: Any) -> asyncio.Future[Any]:
            self._many += 1
            done = hand_over(thread, work, *about)
            done.add_done_callback(self._is_done)
            return done

        loop.run_in_executor = counted  # type: ignore[assignment]

    def _is_done(self, _: object) -> None:
        self._many -= 1

    @property
    def many(self) -> int:
        return self._many + busy.held_back


class Pocket:
    """Stands where the Keychain does. It is none: nothing here asks macOS for anything."""

    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.silent = False
        """It does not answer: macOS asks somebody for their password, and they take their time. Once
        this is over, they have given it."""
        self.refuses = False
        """They have said no."""
        self.asked = 0
        self._waits: set[str] = set()

    def read(self, name: str) -> str | None:
        # A no is an answer, too.
        (self._waits.add if self.silent else self._waits.discard)(name)
        self._answers()
        return self.kept.get(name)

    def says_more_now(self, name: str) -> bool:
        return name in self._waits and not self.silent

    def keep(self, name: str, secret: str) -> None:
        self._answers()
        self.kept[name] = secret

    def forget(self, name: str) -> None:
        self._answers()
        self.kept.pop(name, None)

    def _answers(self) -> None:
        self.asked += 1
        if self.silent or self.refuses:
            raise KeychainSilent("locked")


class Soon(Patience):
    """Waits a hundredth of the time, so that a test need not."""

    def next(self) -> float:
        return super().next() / 100


class Wall(FakeClock):
    """Shows the real time when it begins, because the relay does, and that is noon here. Then it
    stands still, unless somebody lets time pass."""

    @classmethod
    def now(cls) -> Wall:
        import time

        make_it_noon()
        return cls(wall_unix_ms=time.time_ns() // 1_000_000, mono_ns=random.randrange(10**14, 10**15))

    def passes(self, seconds: float) -> None:
        self.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1e9))


class LinkedMac:
    """``folder`` is its disk. What stands there and in its ``pocket`` outlives the process."""

    def __init__(self, folder: Path, name: str = "Mac", *, clock: Wall | None = None) -> None:
        self.folder = folder / name
        self.folder.mkdir(parents=True, exist_ok=True)
        self.name = name
        self.clock = clock or Wall.now()
        self.pocket = Pocket()
        self.computer = f"number of {name}"
        self.idle: float | None = 300.0
        """Nobody is there, unless a test says so."""
        self.paused = False
        self.enabled = True
        self.an_hour: int | None = 2
        self.micros: int | None = 1_500_000
        self.news: list[Any] = []
        self.changes = 0
        self.hear: Callable[[Any], None] = lambda news: None
        self._life: asyncio.Task[object] | None = None

    async def begins(self) -> LinkedMac:
        """Another process, with what the last one has left behind."""

        self.database = SQLiteDatabase(self.folder / "cortex.sqlite3", clock=self.clock)
        await self.database.start()
        self.link = LinkService(
            self.database, self.clock, hear=self._hear, changed=self._changed,
            idle=lambda: self.idle, paused=lambda: self.paused, enabled=self.enabled, app="0.7.0",
            secrets=self.pocket, number=lambda: self.computer,
            computer=lambda: Computer(self.name, "Apple M4"), patience=Soon,
            stays_here=lambda path: None,
        )  # fmt: skip
        self.link.limits.choose(an_hour=self.an_hour, micros=self.micros)
        self.was_new = not await self.link.load()
        self._life = asyncio.create_task(self.link.run())
        _alive.add(self)
        return self

    async def ends(self) -> None:
        """In order: it says goodbye."""

        await self.link.close()
        await self.dies()

    async def dies(self) -> None:
        """At once, and nobody is told."""

        _alive.discard(self)
        if self._life is not None:
            self._life.cancel()
            await asyncio.gather(self._life, return_exceptions=True)
            self._life = None
            await self.database.close()

    async def begins_again(self) -> LinkedMac:
        await self.dies()
        self.clock.restart()
        return await self.begins()

    async def _hear(self, news: Any) -> None:
        self.news.append(news)
        self.hear(news)

    def _changed(self) -> None:
        self.changes += 1

    def heard(self, kind: type) -> list[Any]:
        return [news for news in self.news if isinstance(news, kind)]

    @property
    def is_up(self) -> bool:
        return self.link.status().connected

    @property
    def speaks(self) -> bool:
        """It has the floor."""

        return self.link.status().macs[0].speaks

    async def is_used(self, idle: float = 0.0) -> None:
        """Somebody is there, or was so many seconds ago, and it is this Mac that speaks."""

        self.idle = idle
        self.link.look_now()
        await until(lambda: self.speaks)


def runs_on(name: str, link: LinkService) -> None:
    """The service of a whole Cortex is on a Mac of this kind, and does not wait for long."""

    link._computer = lambda: Computer(name, "Apple M4")
    link._patience = Soon
    link._mark._stays_here = lambda path: None


class WholeMac:
    """Cortex with everybody in it, on a Mac of its own. Of its loops only those run that have to
    do with other Macs: a test lets time pass, and looks."""

    def __init__(self, folder: Path, name: str) -> None:
        self.folder = folder / name
        self.name = name
        self.clock = Wall.now()
        self.pocket = Pocket()
        self._life: list[asyncio.Task[object]] = []

    async def begins(self, **config: Any) -> WholeMac:
        home, before = self.folder / "settings", runtime_daemon.get_config_dir
        home.mkdir(parents=True, exist_ok=True)
        runtime_daemon.get_config_dir = lambda: home
        try:
            self.mac = Mac(
                self.folder / "storage", clock=self.clock, secrets=self.pocket, **config
            )
        finally:
            runtime_daemon.get_config_dir = before
        self.parts, self.window = self.mac.parts, self.mac.window
        self.link, self.sharing = self.parts.link, self.parts.sharing
        runs_on(self.name, self.link)
        await self.mac.begins()
        self._life = [
            asyncio.create_task(loop())
            for loop in (self.link.run, self.sharing.run, self.parts.quiet.run)
        ]
        _alive.add(self)
        return self

    async def ends(self) -> None:
        """In order, as the daemon does it: the link is the last that goes."""

        await self._stop(self._life[1:])
        await self.parts.write_down()
        await self.parts.say_goodbye()
        await self.dies()

    async def dies(self) -> None:
        _alive.discard(self)
        life, self._life = self._life, []
        await self._stop(life)
        if life:
            await self.mac.ends()

    @staticmethod
    async def _stop(loops: Sequence[asyncio.Task[object]]) -> None:
        for task in loops:
            task.cancel()
        await asyncio.gather(*loops, return_exceptions=True)

    @property
    def macs(self) -> dict[str, Any]:
        """The page "Your Macs", as the window has it."""

        return self.window.told("MACS_VIEW")[-1]

    @property
    def is_up(self) -> bool:
        return self.link.status().connected and self.link.brought

    async def is_used(self, idle: float = 0.0) -> None:
        self.mac.played.was_left(idle)
        self.link.look_now()
        await until(lambda: self.link.status().macs[0].speaks)


_alive: WeakSet[LinkedMac | WholeMac] = WeakSet()


def _how_they_stand() -> str:
    """What each Mac knows of the link, and of itself what it has not told yet. A line for each."""

    said: list[str] = []
    for mac in _alive:
        said += [mac.name, f"  link: {mac.link.status()}", *_lines("agreed", mac.link.state)]
        if isinstance(mac, WholeMac):
            said += _lines("not told yet", mac.sharing._waiting)
            said += [f"  {day}: {page}" for day, page in mac.parts.day.pages().items()]
    return "\n".join(said)


def _lines(what: str, shared: Shared) -> list[str]:
    there = {field.name: getattr(shared, field.name) for field in fields(shared)}
    return [f"  {what}, {name}: {value}" for name, value in there.items() if value]


how_things_stand.append(_how_they_stand)


async def let_in(
    host: LinkedMac | WholeMac, guest: LinkedMac | WholeMac, relay: str, *, door: str = DOOR_KEY
) -> None:
    """Link the two, as if a code had been shown and typed in and somebody had said yes."""

    identity = Identity.create()
    info = MacInfo(guest.name, f"{guest.name}, Apple M4", "0.7.0")
    admission = await says_yes(host, Arrival(identity.card(), info), relay, door=door)
    await guest.link.join(admission, Keys(identity, admission.keyring))


async def says_yes(
    host: LinkedMac | WholeMac, arrival: Arrival, relay: str, *, door: str = DOOR_KEY
) -> Admission:
    """Somebody lets this one in. Returns what it is handed."""

    handed: list[Admission] = []

    async def hand_over(admission: Admission) -> bool:
        handed.append(admission)
        return True

    await host.link.let_in(arrival, relay, door, hand_over)
    return handed[0]


@asynccontextmanager
async def linked(
    folder: Path, relay: str, names: Sequence[str], *, an_hour: int = 2
) -> AsyncIterator[tuple[LinkedMac, ...]]:
    """So many, linked and connected. The first has let the others in, and nobody has touched any
    of them for a while."""

    macs = tuple(LinkedMac(folder, name) for name in names)
    try:
        for mac in macs:
            mac.an_hour = an_hour
            await mac.begins()
        for guest in macs[1:]:
            await let_in(macs[0], guest, relay)
        for mac in macs:
            await mac.link.rename(mac.name)
        await until(lambda: all(len(mac.link.others()) == len(macs) - 1 for mac in macs))
        await know_the_same(macs)
        yield macs
    finally:
        for mac in macs:
            await mac.dies()


@asynccontextmanager
async def two_linked(folder: Path, relay: str) -> AsyncIterator[tuple[LinkedMac, LinkedMac]]:
    async with linked(folder, relay, ("Mac Studio", "MacBook")) as (studio, book):
        yield studio, book


@asynccontextmanager
async def two_whole(
    folder: Path, relay: str, *, before: Callable[[WholeMac, WholeMac], Awaitable[object]] | None = None
) -> AsyncIterator[tuple[WholeMac, WholeMac]]:
    """The same with all of Cortex on each of them. ``before`` is what happened until they were
    linked."""

    studio, book = WholeMac(folder, "Mac Studio"), WholeMac(folder, "MacBook")
    try:
        for mac in (studio, book):
            await mac.begins()
            mac.mac.played.was_left(300)
        if before is not None:
            await before(studio, book)
        await let_in(studio, book, relay)
        await know_the_same((studio, book))
        yield studio, book
    finally:
        for mac in (studio, book):
            await mac.dies()


async def know_the_same(macs: Sequence[LinkedMac] | Sequence[WholeMac]) -> None:
    """Wait until nothing is on its way any more, and all of it is on every disk."""

    first = macs[0].link
    await until(lambda: all(
        mac.is_up and not mac.link.status().unsent and mac.link.state == first.state for mac in macs
    ))
    for mac in macs:
        await mac.link._news.join()


__all__ = [
    "AtWork", "LinkedMac", "Patient", "Pocket", "Soon", "Wall", "WholeMac", "know_the_same", "let_in",
    "linked", "runs_on", "says_yes", "two_linked", "two_whole",
]  # fmt: skip
