"""The relay as a program anyone can run.

::

    python -m cortex.link.server --data /var/lib/cortex-relay --door-key-file door-key

One process serves any number of links from one SQLite file. What a link means
is decided in :mod:`cortex.link.relay`; this module only moves letters between
connections, that class and the disk. It keeps one order: first the records,
all of an answer's or none, and only then the letters. If the disk refuses,
nobody hears a word, and the relay is built again from what the disk holds.

Three addresses, the same as those of the Worker in ``relay/cloudflare``:

``GET /v1/link/<space>``                   a WebSocket for one linked Mac
``GET /v1/meet/<mailbox>?as=host|guest``   a WebSocket for a first meeting
``GET /``                                  one sentence that says what this is

Only those who know the door key may open a link or call a meeting. A guest does
not know it yet and gets in where a host is waiting.

A refusal and a goodbye mean what their number says. Their words are for people,
and some come from a library. One number can mean two things: 409 says that there
is a host already, or a guest. That may be the very Mac that asks, whose last
connection broke and is not known to be over yet. Then a new code is quicker than
waiting.

It belongs on a machine that stays awake, behind something that speaks TLS:
the letters are sealed, but the door key is not. See ``relay/README.md``.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import errno
import fcntl
import hmac
import json
import logging
import os
import re
import resource
import signal
import sqlite3
import sys
import time
import traceback
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from http import HTTPStatus
from ipaddress import IPv6Address, ip_address, ip_network
from itertools import count
from pathlib import Path
from typing import Any, Literal, TypeVar, cast

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.frames import DATA_OPCODES, Frame
from websockets.http11 import Request, Response
from websockets.protocol import Event

from cortex.link import wire
from cortex.link.meeting import MEETING_MS, Meeting
from cortex.link.relay import HEAD_MS, Outcome, Page, Relay, cut_page

T = TypeVar("T")

SENTENCE = (
    "This is a relay for linked Macs that run Cortex: it passes on their letters, "
    "which are sealed before they get here, and cannot read any of them.\n"
)

# -- limits -----------------------------------------------------------------
# None of these is in the way of Macs that are well. ``relay/cloudflare`` has the
# same ones where its host allows it.

HELLO_MS = 10_000
HELLO_CHARS = 4 * 1024
"""A Mac says at once who it is, in less than a thousand characters. Whoever has not
by then never will, and must not keep a place that somebody else may need."""

MOST_PARTS = 1_000
"""How many things a letter may consist of. Sixty-four uses of a limit are the most
that a Mac ever lists, in 200 parts. A letter with room for 700,000 would take a
quarter of a second to read, and nobody else is heard meanwhile."""

MOST_PIECES = 1_000
"""Into how many pieces a letter may be cut. A Mac sends it in one, but something on
the way may pass it on as it comes in."""

A_SIP = 4 * 1024
"""How much of what somebody sends is looked at before it is counted. There is room for
680 empty pings in it, which take some milliseconds."""

VISITS_A_MINUTE = 60
LINES_AN_ADDRESS = 32
LETTERS_A_MINUTE = 3_000
CHARS_A_MINUTE = 32 * 1024 * 1024
"""What everybody at one address may ask for, taken together. A family or an office
shares one. Each of their Macs keeps one connection, which it renews a few times a
day, and says a few things a minute. Only after the relay went back to an old copy
does each hand in some hundred entries at once. Should that be too much, it is sent
away, returns, and goes on where it stopped. Pings count like letters, and so does
each piece of a letter."""

OWN_LETTERS = 100
OWN_CHARS = 1024 * 1024
"""What each connection may say in a minute before that is counted. So a Mac that says
little is not sent away because another one at its address says too much."""

LINES = 200
OPEN_FILES = 4_096
"""All connections together, and beside them those who have not said yet what they
want. macOS gives a program 256 open files unless it asks for more."""

UNREAD_CHARS = 8 * 1024 * 1024
"""What may wait for a connection that does not read, such as that of a laptop
whose lid was just closed. Then it is cut off, and asks again when it is back."""

PING_S = 30
PONG_S = 120
"""How often to ask a connection whether it is still there, and how long to wait
for a sign of life. The answer waits its turn behind everything a Mac has just
sent, which may be a minute's work for a slow disk."""

STOP_S = 5
"""How long goodbyes may take, and how long a visitor to say what they want. So
nobody at the door holds up the end for longer than somebody inside."""

LOOK_AROUND_S = 60
"""How often to do what no letter asks for: see :meth:`Server._look_around`."""

CLOCK_OFF_MS = 60_000
"""How far the machine's clock may be from the relay's. A Mac holds back what it
writes while its clock and the relay's are five minutes apart."""

LOCKED_MS = 5_000
"""How long to wait for somebody else who is writing to the records."""

SHORTEST_KEY = 16
"""A shorter door key is guessed."""


# -- the disk ---------------------------------------------------------------


class FolderInUse(RuntimeError):
    """Another relay keeps its records there. Two would each grant the floor."""


class Records:
    """The records of all links, in one SQLite file.

    Everything here may block, so :class:`Server` does it on a thread of its
    own, and always on the same one.
    """

    def __init__(self, folder: Path) -> None:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._lock = (folder / "relay.lock").open("w")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self._lock.close()
            raise FolderInUse(f"another relay is already using {folder}") from error
        self._db = sqlite3.connect(
            folder / "relay.sqlite3", isolation_level=None, timeout=LOCKED_MS / 1000
        )
        for line in (
            "PRAGMA journal_mode = WAL",
            # A letter may only leave once its records are safe from a power cut.
            # An ordinary fsync does not promise that on macOS; this one does.
            "PRAGMA synchronous = FULL",
            "PRAGMA fullfsync = ON",
            # What is removed is overwritten, not only given free.
            "PRAGMA secure_delete = ON",
            "CREATE TABLE IF NOT EXISTS records (space TEXT, key TEXT, value TEXT NOT NULL,"
            " PRIMARY KEY (space, key)) WITHOUT ROWID",
            "CREATE INDEX IF NOT EXISTS offers ON records (key) WHERE key = 'head'",
        ):
            self._db.execute(line)

    def load(self, space: str) -> dict[str, Any]:
        """Everything about a link except its log entries, which a relay never needs."""

        rows = self._db.execute(
            "SELECT key, value FROM records WHERE space = ?1 AND key < 'entry/'"
            " UNION ALL SELECT key, value FROM records WHERE space = ?1 AND key >= 'entry0'",
            (space,),
        )
        return {key: json.loads(value) for key, value in rows}

    def keep(self, space: str, records: Mapping[str, str | None]) -> None:
        """Write and remove records: all of it or none."""

        written = [(space, key, value) for key, value in records.items() if value is not None]
        removed = [(space, key) for key, value in records.items() if value is None]
        self._db.execute("BEGIN IMMEDIATE")
        try:
            self._db.executemany("REPLACE INTO records VALUES (?, ?, ?)", written)
            self._db.executemany("DELETE FROM records WHERE space = ? AND key = ?", removed)
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise

    def page(self, space: str, page: Page) -> str | None:
        """The letter with the entries that ``page`` asks for, if one is due."""

        return cut_page(self._entries(space, page), page.n)

    def _entries(self, space: str, page: Page) -> Iterator[str]:
        """Entries log by log, read only as far as somebody asks for them."""

        logs = self._db.execute(
            "SELECT substr(key, 5) FROM records"
            " WHERE space = ? AND key > 'tip/' AND key < 'tip0' ORDER BY key",
            (space,),
        ).fetchall()
        for (mac,) in logs:
            if page.only in (None, mac):
                after = f"entry/{mac}/{page.after.get(mac, 0):010d}"
                rows = self._db.execute(
                    "SELECT value FROM records WHERE space = ? AND key > ? AND key < ? ORDER BY key",
                    (space, after, f"entry/{mac}0"),
                )
                yield from (value for (value,) in rows)

    def old_offers(self, before: int) -> list[str]:
        """Links in which nobody has said since then where they left off."""

        rows = self._db.execute("SELECT space, value FROM records WHERE key = 'head'")
        return [space for space, value in rows if json.loads(value)["at"] <= before]

    def forget(self) -> None:
        """Empty SQLite's own log, where all that was removed can still be read.

        Whoever is reading the file just now, to take a copy, keeps it as it is. They
        are not waited for: this is done again and again.
        """

        self._db.execute("PRAGMA busy_timeout = 0")
        try:
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self._db.execute(f"PRAGMA busy_timeout = {LOCKED_MS}")

    def close(self) -> None:
        self._db.close()
        self._lock.close()


# -- time -------------------------------------------------------------------


def _steady_ms() -> int:
    """Time since the machine started, sleep included. Nobody can set it."""

    clock = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)
    return time.clock_gettime_ns(clock) // 1_000_000


class Clock:
    """The time of day, read once at the start and counted from there.

    Were it read again and again, somebody correcting the machine's clock could
    end a grant here while its holder still relies on it. So a correction is
    taken for what it is, a new start: the server gets a new clock, and every
    relay is built again as one that nobody was watching.
    """

    def __init__(self) -> None:
        self._offset = time.time_ns() // 1_000_000 - _steady_ms()

    def now(self) -> int:
        return self._offset + _steady_ms()


# -- connections ------------------------------------------------------------


@dataclass(slots=True)
class Meter:
    """Counts what somebody does within a minute."""

    most: int
    _since: float = float("-inf")
    _sum: int = 0

    def allows(self, amount: int = 1) -> bool:
        now = time.monotonic()
        if now - self._since >= 60:
            self._since, self._sum = now, 0
        self._sum += amount
        return self._sum <= self.most

    @property
    def idle(self) -> bool:
        return time.monotonic() - self._since >= 60


@dataclass(slots=True, eq=False)
class Home:
    """Everybody at one address, and what they do within a minute, taken together."""

    visits: Meter = field(default_factory=lambda: Meter(VISITS_A_MINUTE))
    letters: Meter = field(default_factory=lambda: Meter(LETTERS_A_MINUTE))
    chars: Meter = field(default_factory=lambda: Meter(CHARS_A_MINUTE))

    @property
    def idle(self) -> bool:
        return self.visits.idle and self.letters.idle and self.chars.idle


class Visitor(ServerConnection):
    """A connection that takes up no more time and memory than the limits above allow.

    The library hands over one letter after another. But before that it has read all
    that was sent, has answered every ping, and has kept every piece of a letter.
    """

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self.home = Home()
        """Where it comes from. Until that is known, a place of its own."""
        self.why_gone = ""
        self._letters = Meter(OWN_LETTERS)
        self._chars = Meter(OWN_CHARS)
        self._pieces = 0

    def cut_off(self, why: str) -> None:
        """End it without a goodbye, which would only join what nobody reads."""

        self.why_gone = why
        self.transport.abort()

    def pause_writing(self) -> None:
        """More waits than the network takes. Give it time, but not for ever.

        The library would not notice that nobody is there any more: its pings now wait
        behind all the rest.
        """

        super().pause_writing()
        self._stuck = self.loop.call_later(PONG_S, self.cut_off, "did not read")

    def resume_writing(self) -> None:
        super().resume_writing()
        self._stuck.cancel()

    def data_received(self, data: bytes) -> None:
        for start in range(0, len(data), A_SIP):
            if not self.why_gone:
                super().data_received(data[start : start + A_SIP])

    def process_event(self, event: Event) -> None:
        if isinstance(event, Frame) and not self.why_gone and self._is_too_much(event):
            # What came before still counts. What comes now is not even looked at.
            self.why_gone = "too much at once"
            self.protocol.fail(1008, self.why_gone)
            self.send_data()
            self.loop.call_later(STOP_S, self.transport.abort)
        if not self.why_gone:
            super().process_event(event)

    def _is_too_much(self, frame: Frame) -> bool:
        """Count a letter, a piece of one, or a ping."""

        chars = len(frame.data)
        few = self._letters.allows() or self.home.letters.allows()
        short = self._chars.allows(chars) or self.home.chars.allows(chars)
        if frame.opcode in DATA_OPCODES:
            self._pieces = 0 if frame.fin else self._pieces + 1
        return not few or not short or self._pieces > MOST_PIECES


class HungUp(Exception):
    """This connection has to end, and why."""

    def __init__(self, code: int, why: str) -> None:
        super().__init__(why)
        self.code = code
        self.why = why


@dataclass(slots=True, eq=False)
class Line:
    """One open connection.

    Letters wait in line here, so that nobody waits for a Mac that does not read.
    """

    name: str
    socket: Visitor
    known: tuple[str, str, str | None] | None = None
    """What the relay needs to recognise this connection after it was rebuilt.
    ``None`` once it has hung up."""
    _waiting: asyncio.Queue[str | HungUp] = field(default_factory=asyncio.Queue)
    _unread: int = 0

    def post(self, text: str) -> None:
        self._unread += len(text)
        if self._unread > UNREAD_CHARS:
            self.socket.cut_off("did not read")
        else:
            self._waiting.put_nowait(text)

    def hang_up(self, code: int = 1000, why: str = "") -> None:
        """Say everything that was to be said, and then goodbye.

        Somebody who does not read would keep both waiting, so that has an end.
        """

        self._waiting.put_nowait(HungUp(code, why))
        asyncio.get_running_loop().call_later(STOP_S, self.socket.transport.abort)

    async def deliver(self) -> None:
        """Pass on what waits, until there is nobody left to pass it to."""

        with contextlib.suppress(ConnectionClosed):
            while isinstance(letter := await self._waiting.get(), str):
                await self.socket.send(letter)
                self._unread -= len(letter)
            await self.socket.close(letter.code, letter.why)

    async def hear(
        self, until: float | None = None, *, most: int = wire.MAX_FRAME_CHARS
    ) -> dict[str, Any]:
        """The next letter. Anything that is not one ends the connection."""

        async with asyncio.timeout_at(until):
            said = await self.socket.recv()
        if len(said) > most:
            raise HungUp(1009, "too long")
        return read(said)

    async def ignore(self) -> None:
        """Let whatever still arrives pass by until the connection is closed.

        Otherwise the other side's goodbye would wait behind it, unread.
        """

        with contextlib.suppress(ConnectionClosed):
            while True:
                await self.socket.recv()


def read(said: str | bytes) -> dict[str, Any]:
    """Take what somebody said for a letter, or hang up on them."""

    try:
        if isinstance(said, bytes) or sum(map(said.count, "[{,")) > MOST_PARTS:
            raise wire.Malformed("not text, or too many parts")
        return wire.unpack(said)
    except wire.Malformed as error:
        raise HungUp(1007, "not a letter") from error


# -- one link ---------------------------------------------------------------


class Link:
    """One link, for as long as any of its Macs is connected.

    Things happen to it one at a time. While one of them waits for the disk, the
    next waits here, and other links go on.
    """

    def __init__(self, space: str, server: Server) -> None:
        self.space = space
        self.lines: dict[str, Line] = {}
        self._server = server
        self._relay: Relay | None = None
        self._clock: Clock | None = None
        """The one that the relay in memory has gone by."""
        self._founded = False
        self._turn = asyncio.Lock()

    async def connect(self, line: Line, audience: str) -> None:
        self.lines[line.name] = line
        await self._handle(lambda relay, _: relay.connect(line.name, audience))

    async def receive(self, line: Line, letter: dict[str, Any]) -> None:
        clock = await self._handle(lambda relay, now: relay.receive(line.name, letter, now))
        if self._founded:
            # From here on somebody has been counting time for this link.
            self._server.watched[self.space] = clock
        else:
            self._server.watched.pop(self.space, None)

    async def disconnect(self, line: Line) -> None:
        try:
            await self._handle(lambda relay, now: relay.disconnect(line.name, now))
        finally:
            del self.lines[line.name]

    async def forget_the_offer(self) -> None:
        """Where somebody left off is news for one day, also if nobody comes to ask for it. The Macs
        know that by themselves, so they are not told."""

        async with self._turn:
            self._relay = None  # It is built again from the records.
            await self._server.on_disk(self._server.records.keep, self.space, {"head": None})

    async def _handle(self, event: Callable[[Relay, int], Outcome]) -> Clock:
        """Let the relay answer one thing: keep first, then send, then hang up."""

        async with self._turn:
            clock = self._server.clock
            relay = self._relay if self._clock is clock else None
            relay = relay or await self._wake(clock)
            # Until all is done the relay's memory may be ahead of its records.
            # If anything fails, the records are right and the memory goes.
            self._relay, self._clock = None, clock
            outcome = event(relay, clock.now())
            letters = _written(outcome)
            await self._commit(outcome.keep)
            for name, letter in letters:
                self.lines[name].post(letter)
            for page in outcome.pages:
                text = await self._server.on_disk(self._server.records.page, self.space, page)
                if text is not None:
                    self.lines[page.line].post(text)
            for name in outcome.close:
                self.lines[name].hang_up()
            for name, line in self.lines.items():
                line.known = relay.describe(name)
            self._relay = relay
            return clock

    async def _wake(self, clock: Clock) -> Relay:
        """Build the relay from its records, and give it back its connections."""

        stored = await self._server.on_disk(self._server.records.load, self.space)
        self._founded = "roster/0001" in stored
        unwatched = self._server.watched.get(self.space) is not clock
        relay = Relay(self.space, stored, unwatched=unwatched)
        for name, line in self.lines.items():
            if line.known is not None:
                relay.resume(name, *line.known)
        return relay

    async def _commit(self, records: Mapping[str, Any]) -> None:
        """Write the records, if there are any and there is a link they belong to.

        A link begins with its founder and ends with its last Mac. What strangers
        say to one that does not exist is not worth a row, or they could fill
        the disk by making up names.
        """

        if "roster/0001" in records:
            self._founded = records["roster/0001"] is not None
        elif not self._founded:
            return
        if records:
            written = {
                key: None if value is None else wire.pack(value) for key, value in records.items()
            }
            await self._server.on_disk(self._server.records.keep, self.space, written)


def _written(outcome: Outcome) -> list[tuple[str, str]]:
    """Every letter as text. One that goes to several Macs is written once."""

    texts: dict[int, str] = {}
    for _, letter in outcome.send:
        if id(letter) not in texts:
            texts[id(letter)] = wire.pack(letter)
    return [(line, texts[id(letter)]) for line, letter in outcome.send]


# -- the server -------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    """Where to listen, where to keep the records, and whom to let in.

    There is no relay without a door key. Nobody could read anything without one
    either, but anybody could fill the disk.
    """

    data: Path
    door_key: str = field(repr=False)
    host: str = "127.0.0.1"
    port: int = 9474
    name: str | None = None

    def __post_init__(self) -> None:
        plain = self.door_key.isascii() and self.door_key.isprintable()
        if len(self.door_key) < SHORTEST_KEY or not plain:
            raise ValueError(f"a door key is one line of at least {SHORTEST_KEY} plain characters")


Role = Literal["host", "guest"]
Way = tuple[Literal["link"] | Role, str]

_WAYS = re.compile(
    r"/v1/(?:link/(?P<space>[0-9a-f]{32})|meet/(?P<mailbox>[0-9a-f]{32})\?as=(?P<role>host|guest))"
)
_HINDRANCES = {
    "nobody there": HTTPStatus.NOT_FOUND,
    "taken": HTTPStatus.CONFLICT,
    "over": HTTPStatus.GONE,
}


def _way(path: str) -> Way | None:
    """What an address asks for, if it is one of the two that lead anywhere."""

    found = _WAYS.fullmatch(path)
    if found is None:
        return None
    if found["space"] is not None:
        return "link", found["space"]
    return cast(Role, found["role"]), found["mailbox"]


class Server:
    """All links and meetings of one relay."""

    def __init__(self, settings: Settings, *, log: Callable[..., None] | None = None) -> None:
        self.settings = settings
        self.records: Records
        self.clock = Clock()
        self.watched: dict[str, Clock] = {}
        """Links whose time has been counted since this process started, and by
        which clock. If that is not the present one, nobody was counting."""
        self._log = log or say
        self._disk = ThreadPoolExecutor(1, thread_name_prefix="relay-disk")
        self._links: dict[str, Link] = {}
        self._meetings: dict[str, Meeting] = {}
        self._names = count(1)
        self._lines: dict[str, Line] = {}
        """Every open connection by its name, also those at a meeting."""
        self._homes: dict[str, Home] = {}
        self._happened: Counter[str] = Counter()

    async def on_disk(self, work: Callable[..., T], *args: Any) -> T:
        """Do something with the records without holding up anybody's connection."""

        return await asyncio.get_running_loop().run_in_executor(self._disk, partial(work, *args))

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncIterator[int]:
        """Serve, and give the port. On the way out everybody is told goodbye."""

        self.records = await self.on_disk(Records, self.settings.data)
        try:
            async with self._front() as port, self._janitor():
                self._log("started", host=self.settings.host, port=port)
                yield port
        finally:
            await self.on_disk(self.records.close)
            self._disk.shutdown()
        self._write_minute()
        self._log("stopped")

    @contextlib.asynccontextmanager
    async def _front(self) -> AsyncIterator[int]:
        library = logging.getLogger("cortex.link.server.websockets")
        library.propagate = False
        library.handlers = [Complaints(self.trouble)]
        front = await serve(
            self._welcome,
            self.settings.host,
            self.settings.port,
            create_connection=Visitor,
            process_request=self._at_the_door,
            compression=None,
            server_header=None,
            open_timeout=STOP_S,
            ping_interval=PING_S,
            ping_timeout=PONG_S,
            close_timeout=STOP_S,
            max_size=wire.MAX_FRAME_CHARS,
            max_queue=1,  # what comes too fast waits in the network, not in memory
            logger=library,
        )
        try:
            yield int(front.sockets[0].getsockname()[1])
        finally:
            front.close(code=1001, reason="the relay stops")
            try:
                async with asyncio.timeout(STOP_S):
                    await front.wait_closed()
            except TimeoutError:
                for line in self._lines.values():
                    line.socket.transport.abort()
                await front.wait_closed()

    # -- every minute ------------------------------------------------------

    @contextlib.asynccontextmanager
    async def _janitor(self) -> AsyncIterator[None]:
        """Somebody who looks around now and then, whatever happens."""

        async def rounds() -> None:
            while True:
                await asyncio.sleep(LOOK_AROUND_S)
                try:
                    await self._look_around()
                except Exception as error:
                    self.trouble(*_what_and_where(error))
                self._write_minute()

        walking = asyncio.create_task(rounds())
        try:
            yield
        finally:
            walking.cancel()

    async def _look_around(self) -> None:
        """Forget who is long gone and what was dropped, and see what time it is."""

        here = {line.socket.home for line in self._lines.values()}
        self._homes = {
            address: home for address, home in self._homes.items() if home in here or not home.idle
        }
        self._compare_clocks()
        for space in await self.on_disk(self.records.old_offers, self.clock.now() - HEAD_MS):
            await (self._links.get(space) or Link(space, self)).forget_the_offer()
        await self.on_disk(self.records.forget)

    def _compare_clocks(self) -> None:
        """See whether the machine's clock was set, or the whole machine stood still."""

        clock = Clock()
        off_ms = clock.now() - self.clock.now()
        if abs(off_ms) > CLOCK_OFF_MS:
            self.clock = clock
            self._log("clock was set", by_s=off_ms // 1000)
            for link in self._links.values():
                for line in link.lines.values():
                    # They heard the wrong time when they came. They come back at
                    # once, as after any new start, and hear the right one.
                    line.hang_up(1012, "the clock was set")

    def _write_minute(self) -> None:
        if self._happened:
            self._log("minute", open=len(self._lines), links=len(self._links), **self._happened)
            self._happened.clear()

    def trouble(self, what: str, where: str) -> None:
        """Say what failed and where, but not with which data.

        The same trouble is said once a minute and then only counted: the log may be
        on the disk that is full, and every Mac tries again and again.
        """

        happened = f"trouble: {what} at {where}"
        if not self._happened[happened]:
            self._log("trouble", what=what, where=where)
        self._happened[happened] += 1

    # -- at the door -------------------------------------------------------

    def _at_the_door(self, socket: ServerConnection, request: Request) -> Response | None:
        """Decide from the request alone. ``None`` lets the visitor in.

        A visit counts once nothing else is in its way. Otherwise a page that is open
        on a linked Mac, or a neighbour behind the same address, could use up all
        that the Macs there may make.
        """

        if request.path == "/" and request.method == "GET":
            return socket.respond(HTTPStatus.OK, SENTENCE)
        way = _way(request.path)
        if way is None:
            return self._refuse(socket, HTTPStatus.NOT_FOUND, "nothing here")
        kind, name = way
        if "Origin" in request.headers:
            # Browsers always say which page they act for. No page has any
            # business here, not even one that is open on a linked Mac.
            return self._refuse(socket, HTTPStatus.FORBIDDEN, "not for web pages")
        if kind != "guest" and not self._knows_the_key(request):
            refusal = self._refuse(socket, HTTPStatus.UNAUTHORIZED, "door key needed")
            refusal.headers["WWW-Authenticate"] = "Bearer"
            return refusal
        audience = _audience(request)
        if not audience or audience != (self.settings.name or audience):
            return self._refuse(socket, HTTPStatus.MISDIRECTED_REQUEST, "meant for another relay")
        if kind != "link":
            now = _steady_ms()
            hindrance = (self._meetings.get(name) or Meeting(now)).hindrance(kind, now)
            if hindrance is not None:
                return self._refuse(socket, _HINDRANCES[hindrance], hindrance)
        home = self._home(socket, request)
        if sum(line.socket.home is home for line in self._lines.values()) >= LINES_AN_ADDRESS:
            return self._refuse(socket, HTTPStatus.TOO_MANY_REQUESTS, "too many connections")
        if len(self._lines) >= LINES:
            return self._refuse(socket, HTTPStatus.SERVICE_UNAVAILABLE, "no room left")
        if not home.visits.allows():
            return self._refuse(socket, HTTPStatus.TOO_MANY_REQUESTS, "too many visits")
        return None

    def _knows_the_key(self, request: Request) -> bool:
        shown = ", ".join(request.headers.get_all("Authorization"))
        return hmac.compare_digest(shown.encode(), f"Bearer {self.settings.door_key}".encode())

    def _home(self, socket: ServerConnection, request: Request) -> Home:
        return self._homes.setdefault(_address(socket, request), Home())

    def _refuse(self, socket: ServerConnection, status: HTTPStatus, why: str) -> Response:
        self._happened[f"refused: {why}"] += 1
        return socket.respond(status, f"{why}\n")

    # -- inside ------------------------------------------------------------

    async def _welcome(self, socket: ServerConnection) -> None:
        """Serve one connection from beginning to end, and forget it in any case."""

        request, visitor = cast(Request, socket.request), cast(Visitor, socket)
        visitor.home = self._home(socket, request)
        line = Line(f"line {next(self._names)}", visitor)
        self._lines[line.name] = line
        self._happened["opened"] += 1
        writer = asyncio.create_task(line.deliver())
        try:
            await self._serve(line, request)
            await line.ignore()
        finally:
            writer.cancel()
            del self._lines[line.name]

    async def _serve(self, line: Line, request: Request) -> None:
        """Talk with a visitor until one of us has had enough, and say goodbye."""

        kind, name = cast(Way, _way(request.path))
        try:
            if kind == "link":
                await self._serve_link(line, name, _audience(request))
            else:
                await self._serve_meeting(line, name, kind)
            line.hang_up()
        except ConnectionClosed:
            if line.socket.why_gone:
                self._happened[f"closed: {line.socket.why_gone}"] += 1
        except HungUp as reason:
            self._happened[f"closed: {reason.why}"] += 1
            line.hang_up(reason.code, reason.why)
        except Exception as error:
            self.trouble(*_what_and_where(error))
            line.hang_up(1011, "something went wrong here")

    async def _serve_link(self, line: Line, space: str, audience: str) -> None:
        link = self._links.setdefault(space, Link(space, self))
        patience = asyncio.get_running_loop().time() + HELLO_MS / 1000
        try:
            await link.connect(line, audience)
            while line.known is not None:
                stranger = line.known[2] is None
                try:
                    letter = await (
                        line.hear(patience, most=HELLO_CHARS) if stranger else line.hear()
                    )
                except TimeoutError as error:
                    raise HungUp(1008, "said nothing") from error
                self._happened["letters"] += 1
                await link.receive(line, letter)
        finally:
            try:
                await link.disconnect(line)
            finally:
                if not link.lines:
                    # A relay is cheap to build again. Nobody can tell it was gone.
                    del self._links[space]

    async def _serve_meeting(self, line: Line, mailbox: str, role: Role) -> None:
        now = _steady_ms()
        meeting = self._meetings.get(mailbox) or Meeting(now)
        hindrance = meeting.join(line.name, role, now)
        if hindrance is not None:
            raise HungUp(1008, hindrance)
        self._meetings[mailbox] = meeting
        left_ms = meeting.opened_at + MEETING_MS - now
        ends, why = asyncio.get_running_loop().time() + left_ms / 1000, "nobody there"
        try:
            while True:
                try:
                    letter = await line.hear(ends)
                except TimeoutError as error:
                    why = "over"
                    raise HungUp(1000, why) from error
                readers = meeting.pass_on(line.name, letter)
                if not readers:
                    raise HungUp(1008, "refused" if len(meeting.lines) > 1 else "nobody there")
                for reader in readers:
                    self._lines[reader].post(wire.pack(letter))
        finally:
            meeting.leave(line.name)
            if role == "host":
                for guest in meeting.lines:
                    self._lines[guest].hang_up(1000, why)
            if not meeting.lines:
                del self._meetings[mailbox]


def _audience(request: Request) -> str:
    """The address the visitor dialled."""

    return ", ".join(request.headers.get_all("Host")).lower()


def _address(socket: ServerConnection, request: Request) -> str:
    """Whom a visit is counted against."""

    address = ip_address(socket.remote_address[0])
    if address.is_loopback:
        # A proxy on this machine. It adds the visitor's address at the end; what
        # stands before that is only what the visitor claims.
        passed_on = ",".join(request.headers.get_all("X-Forwarded-For")).rpartition(",")[2]
        with contextlib.suppress(ValueError):
            address = ip_address(passed_on.strip())
    if isinstance(address, IPv6Address) and address.ipv4_mapped is None:
        # Everybody with IPv6 has at least this many addresses of their own.
        return str(ip_network((address, 64), strict=False))
    return str(address)


# -- the program ------------------------------------------------------------


def _what_and_where(error: BaseException) -> tuple[str, str]:
    """An error without its data: only its kind, and the place in the program."""

    # What SQLite or the system calls it: SQLITE_FULL and ENOSPC both mean a full disk.
    code = getattr(error, "sqlite_errorname", "") or errno.errorcode.get(getattr(error, "errno", 0), "")
    trace = traceback.extract_tb(error.__traceback__)
    where = f"{Path(trace[-1].filename).name}:{trace[-1].lineno} {trace[-1].name}" if trace else "?"
    return f"{type(error).__name__} {code}".strip(), where


class Complaints(logging.Handler):
    """Hears of errors that a library caught, and passes them on without their data."""

    def __init__(self, tell: Callable[[str, str], None]) -> None:
        super().__init__(logging.ERROR)
        self._tell = tell

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        if error is None:
            self._tell(record.name, f"{record.filename}:{record.lineno} {record.funcName}")
        else:
            self._tell(*_what_and_where(error))


def say(event: str, **facts: Any) -> None:
    """Write one line of JSON: counts and reasons.

    No address, link or Mac ever appears. Logs are kept, copied and forgotten
    about, and who worked when is nobody's business.
    """

    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with contextlib.suppress(OSError, ValueError):
        # If there is no room for the log, there is still work to do.
        print(json.dumps({"at": at, "event": event, **facts}), file=sys.stderr, flush=True)


async def run(settings: Settings) -> None:
    """Serve until somebody asks this process to stop."""

    stop = asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    server = Server(settings)
    logging.basicConfig(handlers=[Complaints(server.trouble)])
    async with server.running():
        await stop.wait()


def read_settings(argv: list[str] | None = None) -> Settings:
    """Options come from the command line, or else from the environment."""

    parser = argparse.ArgumentParser(
        prog="python -m cortex.link.server",
        description="A relay for linked Macs that run Cortex. It cannot read what it passes on.",
    )

    def option(name: str, about: str, default: Any = None, kind: Callable[[str], Any] = str) -> None:
        variable = f"CORTEX_RELAY_{name.replace('-', '_').upper()}"
        parser.add_argument(
            f"--{name}", default=os.environ.get(variable, default), type=kind, help=f"{about} [{variable}]"
        )

    option("data", "folder for the records; created if it is not there", kind=Path)
    option("door-key-file", "file with the secret that lets your Macs in", kind=Path)
    option("name", "address the Macs dial; whoever dialled another one is turned away")
    option("host", "address to listen on; %(default)s unless given", Settings.host)
    option("port", "port to listen on; %(default)s unless given", Settings.port, int)
    args = parser.parse_args(argv)
    if args.data is None:
        parser.error("say where to keep the records, with --data")
    if args.door_key_file is None:
        parser.error("say which door key lets your Macs in, with --door-key-file")
    name = args.name.lower() if args.name else None
    try:
        door_key = args.door_key_file.read_text(encoding="ascii").strip()
        return Settings(args.data, door_key, args.host, args.port, name)
    except (OSError, ValueError) as error:
        parser.error(f"there is no door key in {args.door_key_file}: {error}")


def main(argv: list[str] | None = None) -> None:
    settings = read_settings(argv)
    os.umask(0o077)
    files, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    with contextlib.suppress(OSError, ValueError):  # somebody else has set a lower limit
        resource.setrlimit(resource.RLIMIT_NOFILE, (max(files, OPEN_FILES), most))
    try:
        asyncio.run(run(settings))
    except (FolderInUse, OSError, sqlite3.Error) as error:
        sys.exit(f"the relay cannot run: {error}")


if __name__ == "__main__":
    main()
