"""Real Macs at a real relay: joins a node to a socket, and a relay to a process.

The app does this in ``cortex/link/service.py``, with a database, a Keychain and
a person around it. Here a Mac's disk is a dictionary, and the network fails
whenever a test wants it to. The same Macs talk to ``cortex.link.server`` and to
the Worker under ``wrangler dev``: they cannot tell the difference, and a test
that passes at one relay has to pass at the other.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake

from cortex.link import wire
from cortex.link.envelope import Card, Identity, Keyring, new_code, new_id
from cortex.link.meeting import Admission, Guest, Host
from cortex.link.node import Node
from cortex.link.outcome import Instant, News, Outcome
from cortex.link.roster import found
from cortex.link.shared import MacInfo, Shared, Written

ROOT = Path(__file__).resolve().parents[3]
DOOR_KEY = "a key for this test only"
AGAIN_S = 0.1


how_things_stand: list[Callable[[], str]] = []
"""Whoever can say that is asked when somebody has waited in vain. A wait that is in vain once in a
while is no slow Mac: what was said at that moment shows who has lost something."""


async def until(true: Callable[[], Any], *, within: float = 20.0) -> None:
    """Wait for something to become true."""

    ends = time.monotonic() + within
    while not true():
        if time.monotonic() > ends:
            stands = "\n".join(tell() for tell in how_things_stand)
            raise AssertionError(f"it did not happen within {within} seconds\n{stands}")
        await asyncio.sleep(0.01)


def dial(
    url: str, *, door: str = DOOR_KEY, headers: dict[str, str] | None = None, **more: Any
) -> connect:
    """Open a connection the way a Mac does. Without a ``door`` key it is a guest's."""

    key = {"Authorization": f"Bearer {door}"} if door else {}
    return connect(
        url, additional_headers={**key, **(headers or {})}, user_agent_header="Cortex-Link/1",
        compression=None, max_size=wire.MAX_FRAME_CHARS, max_queue=1, proxy=None,
        # After its goodbye the Workers runtime leaves the TCP connection to us.
        close_timeout=1, **more,
    )


# -- Macs -------------------------------------------------------------------


@dataclass
class Mac:
    """One Mac: what survives in ``disk`` and ``keys``, and what runs."""

    url: str
    space: str
    identity: Identity
    keys: Keyring
    disk: dict[str, Any]
    door: str = DOOR_KEY
    news: list[News] = field(default_factory=list)
    heard: list[dict[str, Any]] = field(default_factory=list)
    """Every letter from the relay except entries."""
    online: bool = True
    """Whether the network is there. Set it to take the Mac off the network."""

    @classmethod
    def founder(cls, url: str) -> Mac:
        identity = Identity.create()
        return cls(url, new_id(), identity, Keyring.create(), {"roster": [found(identity)]})

    def __post_init__(self) -> None:
        self._turn = asyncio.Lock()
        self._socket: ClientConnection | None = None
        self._boot()

    def _boot(self) -> None:
        self.node = Node(
            space=self.space, audience=self.url.split("://")[1], identity=self.identity,
            keyring=self.keys, kept=copy.deepcopy(self.disk), now=self.now(), limits={},
        )

    @staticmethod
    def now() -> Instant:
        return Instant(time.time_ns() // 1_000_000, time.monotonic_ns() // 1_000_000)

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncIterator[Mac]:
        """Stay connected, and look around several times a second."""

        tasks = [asyncio.create_task(self._stay_connected()), asyncio.create_task(self._tick())]
        try:
            yield self
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _tick(self) -> None:
        while True:
            await self.do(lambda node, now: node.tick(now))
            await asyncio.sleep(0.2)

    async def _stay_connected(self) -> None:
        while True:
            with contextlib.suppress(OSError, ConnectionClosed, InvalidHandshake):
                if self.online:
                    async with dial(f"{self.url}/v1/link/{self.space}", door=self.door) as self._socket:
                        async for text in self._socket:
                            await self._hear(wire.unpack(str(text)))
            self._socket = None
            self.node.disconnected()
            await asyncio.sleep(AGAIN_S)

    async def _hear(self, letter: dict[str, Any]) -> None:
        if letter["op"] != "entries":
            self.heard.append(letter)
        await self.do(lambda node, now: node.receive(letter, now))

    async def do(self, work: Callable[[Node, Instant], Outcome]) -> None:
        """Something happens on this Mac: keep first, then send, then maybe hang up."""

        async with self._turn:
            outcome = work(self.node, self.now())
            for key, value in copy.deepcopy(outcome.keep).items():
                if value is None:
                    self.disk.pop(key, None)
                else:
                    self.disk[key] = value
            self.news += outcome.news
            if self._socket is not None:
                with contextlib.suppress(ConnectionClosed):
                    for letter in outcome.send:
                        await self._socket.send(wire.pack(letter))
                if outcome.hang_up:
                    await self._socket.close()

    async def write(self, goal: str) -> None:
        """The person sets a goal, which every Mac of theirs should learn."""

        def work(node: Node, now: Instant) -> Outcome:
            return node.share(Shared(goals={goal: Written(goal, node.stamp(now))}), now)

        await self.do(work)

    async def touch(self, idle_ms: int = 0) -> None:
        def work(node: Node, now: Instant) -> Outcome:
            node.touched(now, idle_ms)
            return node.tick(now)

        await self.do(work)

    @property
    def confirmed(self) -> int:
        """How many entries of its own the relay has told this Mac it has."""

        return self.node.books.confirmed

    def may_speak(self) -> bool:
        return self.node.floor.held(self.now().steady_ms)

    @contextlib.asynccontextmanager
    async def asleep(self) -> AsyncIterator[None]:
        """The lid is closed. The connection still looks open from outside."""

        async with self._turn:
            yield

    def lose_connection(self) -> None:
        """The network drops everything on its way, without a goodbye."""

        if self._socket is not None:
            self._socket.transport.abort()

    def last(self, op: str) -> dict[str, Any]:
        return next(letter for letter in reversed(self.heard) if letter["op"] == op)


async def introduce(host: Mac, name: str = "Studio") -> Mac:
    """Link a new Mac the way people do: a code on one screen, typed in on the other."""

    code = new_code()
    here = Host(code)
    guest = Guest(code, Identity.create(), MacInfo(name))
    place = f"{host.url}/v1/meet/{here.place.mailbox}"
    async with dial(f"{place}?as=host", door=host.door) as at_host:
        async with dial(f"{place}?as=guest", door="") as at_guest:
            await at_guest.send(wire.pack(guest.introduce()))
            arrival = here.read(wire.unpack(str(await at_host.recv())))
            await let_in(host, arrival.card)
            node = host.node
            admission = Admission(node.space, host.url, host.door, node.keyring, node.roster)
            await at_host.send(wire.pack(here.admit(admission)))
            admitted = guest.read(wire.unpack(str(await at_guest.recv())))
    disk = {"roster": admitted.roster}
    return Mac(admitted.relay, admitted.space, guest.identity, admitted.keyring, disk, admitted.door)


async def let_in(host: Mac, card: Card) -> None:
    """The person says yes, and the relay agrees."""

    await host.do(lambda node, now: node.link(card))
    await until(lambda: card.mac in host.node.macs)


async def agree(*macs: Mac, within: float = 30.0) -> None:
    """Wait until every Mac knows the same, and the relay has all of it."""

    def settled() -> bool:
        states = [mac.node.state for mac in macs]
        return all(state == states[0] for state in states) and not any(
            mac.node.unsent or mac.node.connection != "up" for mac in macs
        )

    await until(settled, within=within)


# -- relays -----------------------------------------------------------------


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


HELD_BY_A_THREAD = """
import os, signal, subprocess, sys, threading

def cut():
    os.read(0, 1)  # nobody ever writes anything, so this is the end
    os.killpg(0, signal.SIGKILL)

for name in (signal.SIGTERM, signal.SIGINT):
    signal.signal(name, lambda *_: None)  # the relay hears it, too, and it is meant for that
relay = subprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL)
threading.Thread(target=cut, daemon=True).start()
sys.exit(relay.wait())
"""
"""Runs a relay for as long as somebody holds the other end of its standard input.

Whoever runs tests may end them at any moment, and nobody is left then to stop what
they had started. The system closes that end in any case."""


class Program:
    """A relay that runs in a process of its own and can be killed at any moment."""

    home = ROOT

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.port = free_port()
        self.url = f"ws://127.0.0.1:{self.port}"
        self._process: subprocess.Popen[bytes] | None = None
        self.log = folder / "relay.log"

    def command(self) -> list[str]:
        key = self.folder / "door-key"
        key.write_text(DOOR_KEY)
        return [
            sys.executable, "-m", "cortex.link.server", "--data", str(self.folder / "data"),
            "--port", str(self.port), "--door-key-file", str(key),
        ]

    async def start(self, *, within: float = 30.0) -> None:
        """Run it until it answers. If it does not, nothing of it is left."""

        with self.log.open("ab") as log:
            self._process = subprocess.Popen(
                [sys.executable, "-c", HELD_BY_A_THREAD, *self.command()], cwd=self.home,
                env=self.environment(), stdin=subprocess.PIPE, stdout=log, stderr=log,
                start_new_session=True,
            )
        try:
            await until(self._answers, within=within)
        except BaseException:
            self.end(signal.SIGKILL)
            raise

    def environment(self) -> dict[str, str]:
        return {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

    def _answers(self) -> bool:
        assert self._process is not None and self._process.poll() is None, self.log.read_text()
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", self.port), 1) as s:
            s.sendall(f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())
            return b" 200 " in s.recv(100)
        return False

    def end(self, how: signal.Signals) -> int:
        """Send a signal to the relay and everything it started, and wait."""

        assert self._process is not None and self._process.stdin is not None
        # macOS says that this is not permitted when all of them have ended already.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self._process.pid, how)
        code = self._process.wait(timeout=20)
        self._process.stdin.close()
        return code


class Worker(Program):
    """The Worker of ``relay/cloudflare`` in the real runtime, on this machine only."""

    home = ROOT / "relay" / "cloudflare"

    def environment(self) -> dict[str, str]:
        ours = {name: value for name, value in os.environ.items() if "CLOUDFLARE" not in name}
        return {**ours, "WRANGLER_SEND_METRICS": "false", "CI": "1", "NO_UPDATE_NOTIFIER": "1"}

    def command(self) -> list[str]:
        return [
            "node_modules/.bin/wrangler", "dev", "--local", "--ip", "127.0.0.1", "--port", str(self.port),
            "--persist-to", str(self.folder / "state"), "--var", f"DOOR_KEY:{DOOR_KEY}",
            "--show-interactive-dev-session=false",
        ]
