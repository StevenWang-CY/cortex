"""Several Macs of one person and a relay, each a process of its own, as somebody in front of them
knows them: what is pressed goes over HTTP or the socket, and what is seen comes from there.

What is not there: windows, hands, and macOS with its Keychain, its screens and its sleep. ``a_mac.py``
plays these. Everything ends with the test, however that ends: a Mac when nobody holds the other end of
its input any more, and the relay in the same way.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4
from weakref import WeakSet

import httpx
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from cortex.libs.auth import AUTH_TOKEN_FILENAME
from cortex.tests.link.driver import DOOR_KEY, ROOT, free_port, how_things_stand, until
from cortex.tests.process.way import Way
from cortex.tests.support.greeting import greets
from cortex.tests.support.hours import make_it_noon
from cortex.tests.support.linked import Patient


class IsGone(Exception):
    """The process has ended, and nobody there answers any more."""


class Mac:
    """One of them. ``way`` is its network. Beside the time that really passes there is some that a
    test lets pass, and a new process goes on with that."""

    def __init__(self, folder: Path, name: str, way: Way | None = None) -> None:
        self.name, self.home, self.way = name, folder / name, way
        self.home.mkdir(parents=True, exist_ok=True)
        self.port, self.ws_port = free_port(), free_port()
        self.clock = [0, 0, 0]
        """Milliseconds beside the clocks of this computer: passed, slept, set."""
        self.told: dict[str, Any] = {}
        """Of each kind of document the last one."""
        self.is_up = False
        self._process: subprocess.Popen[str] | None = None
        self._line: ClientConnection | None = None
        self._reads: asyncio.Task[None] | None = None
        self._http: httpx.AsyncClient | None = None
        self._turn = asyncio.Lock()
        _made.add(self)

    # -- its process ----------------------------------------------------------------

    @property
    def key(self) -> str:
        there = self.home / "Library" / "Application Support" / "Cortex" / AUTH_TOKEN_FILENAME
        return there.read_text().strip()

    @property
    def log(self) -> str:
        there = self.home / "log"
        return there.read_text("utf-8", "replace") if there.exists() else ""

    async def begins(self) -> Mac:
        self.starts()
        await self.is_there()
        return self

    def starts(self) -> None:
        way = {} if self.way is None else {"CORTEX_TEST_WAY": str(self.way.port)}
        with (self.home / "log").open("a") as log:
            self._process = subprocess.Popen(
                [
                    sys.executable, "-m", "cortex.tests.process.a_mac", str(self.home), str(self.port),
                    str(self.ws_port),
                ],
                cwd=ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                env={
                    **os.environ, "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1",
                    "CORTEX_TEST_CLOCK": json.dumps(self.clock), "CORTEX_TEST_SOON": "1", **way,
                },
            )  # fmt: skip

    async def is_there(self, within: float = 40.0) -> None:
        """Come back once its app is connected, and has been told how things stand."""

        self.told.clear()
        line = await self._is_met(time.monotonic() + within)
        self._line = line
        await self.says("IDENTIFY", client_type="desktop", client_instance_id="desktop_1")
        self._http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.port}", trust_env=False, timeout=30,
            headers={"X-Cortex-Auth-Token": self.key},
        )  # fmt: skip
        self._reads = asyncio.create_task(self._read(line))
        await until(lambda: "MACS_VIEW" in self.told and "DAY_VIEW" in self.told)
        self.is_up = True

    async def _is_met(self, end: float) -> ClientConnection:
        while True:
            if self._process is None or self._process.poll() is not None:
                raise IsGone(f"{self.name} did not begin\n{self.log[-3000:]}")
            with contextlib.suppress(OSError, ConnectionClosed, TimeoutError):
                async with asyncio.timeout(5):
                    line = await connect(f"ws://127.0.0.1:{self.ws_port}", proxy=None, max_size=None)
                    await greets(line, self.key)
                    return line
            assert time.monotonic() < end, f"{self.name} is not there\n{self.log[-3000:]}"
            await asyncio.sleep(0.02)

    async def _read(self, line: ClientConnection) -> None:
        with contextlib.suppress(ConnectionClosed):
            async for raw in line:
                frame = json.loads(raw)
                self.told[frame["type"]] = frame["payload"]

    def is_killed(self) -> None:
        """``kill -9``: nobody has a last word."""

        if self._process is not None:
            self._process.kill()
            self._process.wait(10)
        self._closes()

    async def ends(self, within: float = 25.0) -> int:
        """In order, as when somebody quits."""

        assert self._process is not None
        self._process.send_signal(signal.SIGTERM)
        code = await asyncio.to_thread(self._process.wait, within)
        self._closes()
        return code

    def _closes(self) -> None:
        self.is_up = False
        if self._reads is not None:
            self._reads.cancel()
        if self._process is not None:
            for pipe in (self._process.stdin, self._process.stdout):
                if pipe is not None:
                    with contextlib.suppress(OSError):
                        pipe.close()
        self._process = self._line = self._reads = self._http = None

    # -- what somebody does there -----------------------------------------------------

    async def says(self, about: str, /, **payload: Any) -> None:
        if self._line is None:
            raise IsGone(self.name)
        frame = {"type": about, "payload": payload, "event_id": str(uuid4())}
        await self._line.send(json.dumps(frame))

    async def presses(self, path: str, **body: Any) -> None:
        """A button on the page "Your Macs"."""

        if self._http is None:
            raise IsGone(self.name)
        answer = await self._http.post(f"/link/{path}", json=body)
        assert answer.status_code == 200, f"{self.name}, {path}: {answer.text}"

    async def answers(self, act: str) -> None:
        """A button on the card."""

        card = self.told["SUGGESTION_VIEW"]
        await self.says(
            "SUGGESTION_ACT", id=card["id"], act=act, manifest_sha256=card["manifest_sha256"],
            step_ids=card["step_ids"], request_id=uuid4().hex,
        )  # fmt: skip

    async def pauses(self, minutes: int | None = None, kind: str = "pause") -> None:
        await self.says("PAUSE_ACT", kind=kind, **({} if minutes is None else {"minutes": minutes}))

    async def resumes(self) -> None:
        await self.says("PAUSE_ACT", kind="resume")

    async def names_a_goal(self, title: str) -> None:
        await self.says("GOAL_SET", title=title)

    async def does(self, **what: Any) -> Any:
        """See ``a_mac.py``: somebody touches it, time passes there, or a test asks what it knows."""

        async with self._turn:
            process = self._process
            if process is None or process.stdin is None or process.stdout is None:
                raise IsGone(self.name)
            try:
                process.stdin.write(json.dumps(what) + "\n")
                process.stdin.flush()
                line = await asyncio.to_thread(process.stdout.readline)
            except (OSError, ValueError) as error:
                raise IsGone(self.name) from error
        if not line:
            raise IsGone(self.name)
        for at, name in enumerate(("passes", "sleeps", "is_set")):
            self.clock[at] += round(what.get(name, 0) * 1000)
        self.clock[0] += round(what.get("works", 0) * 6) * 10_000
        answer = json.loads(line)
        assert "error" not in answer, f"{self.name}, {what}: {answer['error']}\n{self.log[-3000:]}"
        return answer["done"]

    async def tells(self) -> dict[str, Any]:
        return dict(await self.does(tells=None))

    async def comes_to(self, within: float = 20.0, **state: Any) -> dict[str, Any]:
        """Wait until it stands like this there."""

        end = time.monotonic() + within
        while not state.items() <= (known := await self.tells()).items():
            assert time.monotonic() < end, f"{self.name} did not come to {state}: {known}"
            await asyncio.sleep(0.02)
        return known

    # -- what somebody sees there -------------------------------------------------------

    @property
    def page(self) -> dict[str, Any]:
        """ "Your Macs"."""

        return dict(self.told["MACS_VIEW"])

    @property
    def day(self) -> dict[str, Any]:
        return dict(self.told["DAY_VIEW"])

    @property
    def quieted(self) -> str:
        """What Today says of a pause, or of Macs that cannot be reached."""

        said = self.day["quieted"]
        return "" if said is None else f"{said['title']} | {said['detail']}"

    @property
    def card(self) -> dict[str, Any]:
        """The last word about a suggestion. ``phase`` is "gone" if there is none."""

        return dict(self.told.get("SUGGESTION_VIEW", {"phase": "gone", "id": ""}))


_made: WeakSet[Mac] = WeakSet()


def _how_they_stand() -> str:
    """What was said last on each of those that run, and the end of what it has written down."""

    return "\n".join(
        f"{mac.name}: {mac.card}\n  {mac.told.get('DAY_VIEW', {}).get('quieted')}\n{mac.log[-2000:]}"
        for mac in _made if mac._process is not None
    )  # fmt: skip


how_things_stand.append(_how_they_stand)


async def link(host: Mac, guest: Mac, relay: Patient) -> None:
    """By hand of both: a code on the one, typed in on the other, and a yes."""

    is_known = len(host.page["macs"]) > 1
    await host.presses("code", **({} if is_known else {"relay": relay.address, "door_key": DOOR_KEY}))
    await until(lambda: host.page["invitation"])
    await guest.presses("join", relay=relay.address, code=host.page["invitation"]["code"])
    await until(lambda: host.page["arrival"])
    await host.presses("answer", yes=True)
    for mac in (host, guest):
        await mac.comes_to(connected=True, brought=True, unsent=0)


async def agree(*macs: Mac, within: float = 30.0) -> None:
    """Wait until all of them know the same, and nothing is on its way."""

    end = time.monotonic() + within
    while True:
        known = await asyncio.gather(*(mac.does(knows=None) for mac in macs))
        there = await asyncio.gather(*(mac.tells() for mac in macs))
        same = all(one["state"] == known[0]["state"] for one in known)
        if same and all(one["connected"] and not one["unsent"] for one in there):
            return
        stands = "\n".join(f"{mac.name}: {one}" for mac, one in zip(macs, there, strict=True))
        assert time.monotonic() < end, f"they do not agree within {within} seconds\n{stands}"
        await asyncio.sleep(0.05)


@asynccontextmanager
async def macs_at_a_relay(
    folder: Path, *names: str, linked: bool = True, kind: type[Patient] = Patient
) -> AsyncIterator[tuple[Patient, Sequence[Mac]]]:
    """So many Macs, each with a network of its own. The first has let the others in, and it is noon."""

    make_it_noon()
    (folder / "relay").mkdir(parents=True, exist_ok=True)
    relay = kind(folder / "relay")
    ways = [await Way(relay.port).opens() for _ in names]
    macs = [Mac(folder, name, way) for name, way in zip(names, ways, strict=True)]
    try:
        for mac in macs:
            mac.starts()
        await asyncio.gather(relay.start(), *(mac.is_there() for mac in macs))
        for guest in macs[1:] if linked else ():
            await link(macs[0], guest, relay)
        yield relay, macs
    finally:
        for mac in macs:
            mac.is_killed()
        for way in ways:
            await way.closes()
        relay.end(signal.SIGKILL)


__all__ = ["IsGone", "Mac", "agree", "link", "macs_at_a_relay"]
