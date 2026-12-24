"""Two Macs and a relay, each a process of its own, from the first code to the last goodbye.

Everything goes the way it goes for a person: the page is pressed over HTTP, and what it shows
comes through the socket. Then each of the three is killed in the middle of it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from cortex.libs.auth import AUTH_TOKEN_FILENAME
from cortex.tests.link.driver import DOOR_KEY, ROOT, free_port, until
from cortex.tests.support.greeting import greets
from cortex.tests.support.linked import Patient


class Mac:
    """One of them, as somebody in front of it knows it."""

    def __init__(self, folder: Path, name: str) -> None:
        self.home = folder / name
        self.home.mkdir()
        self.port, self.ws_port = free_port(), free_port()
        self.told: dict[str, Any] = {}
        """Of each kind of document the last one."""
        self._process: subprocess.Popen[str] | None = None
        self._line: ClientConnection | None = None
        self._reads: asyncio.Task[None] | None = None
        self._turn = asyncio.Lock()

    async def begins(self) -> None:
        with (self.home / "log").open("a") as log:
            self._process = subprocess.Popen(
                [
                    sys.executable, "-m", "cortex.tests.link.one_mac", str(self.home), str(self.port),
                    str(self.ws_port),
                ],
                cwd=ROOT, env={**os.environ, "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"},
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
            )  # fmt: skip
        self.told.clear()
        for _ in range(1_000):
            assert self._process.poll() is None, (self.home / "log").read_text()
            with contextlib.suppress(OSError, ConnectionClosed):
                self._line = await connect(f"ws://127.0.0.1:{self.ws_port}", proxy=None)
                break
            await asyncio.sleep(0.02)
        assert self._line is not None
        key = self.home / "Library" / "Application Support" / "Cortex" / AUTH_TOKEN_FILENAME
        await greets(self._line, key.read_text().strip())
        await self.says("IDENTIFY", client_type="desktop", client_instance_id="desktop_1")
        self._http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.port}", trust_env=False, timeout=30,
            headers={"X-Cortex-Auth-Token": key.read_text().strip()},
        )
        self._reads = asyncio.create_task(self._read(self._line))
        await until(lambda: "MACS_VIEW" in self.told)

    async def _read(self, line: ClientConnection) -> None:
        with contextlib.suppress(ConnectionClosed):
            async for raw in line:
                frame = json.loads(raw)
                self.told[frame["type"]] = frame["payload"]

    def is_killed(self) -> None:
        """``kill -9``: nobody has a last word."""

        assert self._process is not None
        self._process.send_signal(signal.SIGKILL)
        self._process.wait(10)
        self._closes()

    async def ends(self) -> int:
        """In order, as when somebody quits."""

        assert self._process is not None
        self._process.send_signal(signal.SIGTERM)
        code = await asyncio.to_thread(self._process.wait, 20)
        self._closes()
        return code

    def _closes(self) -> None:
        assert self._process is not None
        for pipe in (self._process.stdin, self._process.stdout):
            if pipe is not None:
                pipe.close()
        if self._reads is not None:
            self._reads.cancel()
        self._process = self._line = None

    def is_over(self) -> None:
        if self._process is not None:
            self.is_killed()

    async def says(self, about: str, /, **payload: Any) -> None:
        assert self._line is not None
        frame = {"type": about, "payload": payload, "event_id": str(uuid4())}
        await self._line.send(json.dumps(frame))

    async def presses(self, path: str, **body: Any) -> None:
        answer = await self._http.post(f"/link/{path}", json=body)
        assert answer.status_code == 200, answer.text

    @property
    def page(self) -> dict[str, Any]:
        return dict(self.told["MACS_VIEW"])

    async def does(self, **what: Any) -> Any:
        """Somebody touches it, or time passes there, or Cortex would like to say something."""

        async with self._turn:
            process = self._process
            assert process is not None and process.stdin is not None and process.stdout is not None
            process.stdin.write(json.dumps(what) + "\n")
            process.stdin.flush()
            return json.loads(await asyncio.to_thread(process.stdout.readline))

    async def comes_to(self, within: float = 15.0, **state: Any) -> None:
        """Wait until it stands like this there."""

        async with asyncio.timeout(within):
            while not state.items() <= (known := await self.does()).items():
                await asyncio.sleep(0.02)
        del known


@pytest.fixture
async def linked(tmp_path: Path) -> AsyncIterator[tuple[Mac, Mac, Patient]]:
    """Linked by a code that was shown on the one, typed in on the other, and a yes."""

    (tmp_path / "relay").mkdir()
    relay = Patient(tmp_path / "relay")
    studio, book = Mac(tmp_path, "Mac Studio"), Mac(tmp_path, "MacBook")
    try:
        await asyncio.gather(relay.start(), studio.begins(), book.begins())
        await studio.presses("code", relay=relay.address, door_key=DOOR_KEY)
        await until(lambda: studio.page["invitation"])
        await book.presses("join", relay=relay.address, code=studio.page["invitation"]["code"])
        await until(lambda: studio.page["arrival"])
        assert studio.page["arrival"] == {"label": "MacBook", "model": "MacBook with an Apple M4"}
        await studio.presses("answer", yes=True)
        await until(lambda: [m["label"] for m in book.page["macs"]] == ["MacBook", "Mac Studio"])
        for mac in (studio, book):
            await mac.comes_to(connected=True, brought=True, unsent=0)
        yield studio, book, relay
    finally:
        studio.is_over()
        book.is_over()
        relay.end(signal.SIGKILL)


async def test_two_macs_are_one_desk(linked: tuple[Mac, Mac, Patient]) -> None:
    studio, book, _ = linked

    # Paused here is paused there, and what was said here is known there.
    await studio.says("PAUSE_ACT", kind="pause", minutes=30)
    await until(lambda: book.told["DAY_VIEW"]["quieted"])
    assert "From Mac Studio" in book.told["DAY_VIEW"]["quieted"]["detail"]
    await book.says("PAUSE_ACT", kind="resume")
    await studio.comes_to(paused=False)
    await book.says("GOAL_SET", title="Write the thesis")
    await studio.comes_to(goal="Write the thesis")

    # Only the one they are at says anything, also if both would like to in the same moment.
    await studio.does(idle=12)
    await studio.comes_to(may=True)
    said = await asyncio.gather(*(mac.does(speaks=True) for mac in (studio, book)))
    assert said == [[True, ""], [False, "elsewhere"]]
    await book.does(idle=0)
    await book.comes_to(holds=True)
    await asyncio.gather(studio.does(passes=61), book.does(passes=61))
    await book.comes_to(may=True)
    said = await asyncio.gather(*(mac.does(speaks=True) for mac in (studio, book)))
    assert said == [[False, "elsewhere"], [True, ""]]
    # Two in an hour were allowed, on both of them together.
    assert (await book.does(speaks=True))[1] == "enough"
    await studio.comes_to(marks=2)

    # Whoever quits has a last word, and hands the right to speak over at once.
    await studio.does(idle=11)
    await book.says("GOAL_SET", title="Sleep on it")
    assert await book.ends() == 0
    await studio.comes_to(within=10, holds=True, goal="Sleep on it")
    # They come back to it, and it gets the right back, for they were at the other one before that.
    await book.begins()
    await book.does(idle=0)
    await book.comes_to(holds=True)

    # The lid is closed for longer than the right to speak lasts, and nobody has said so.
    await book.does(sleeps=100)
    assert (await book.does(speaks=True))[0] is False
    await book.says("MAC_NEWS", what="is awake")
    await book.comes_to(connected=True)
    await until(lambda: book.told.get("MAC_NEWS") == {"what": "is awake"})

    await studio.presses("unlink", mac=studio.page["macs"][1]["id"])
    await until(lambda: book.page["trouble"] and book.page["trouble"]["title"] == "This Mac was unlinked.")
    await until(lambda: len(studio.page["macs"]) == 1)
    assert await asyncio.gather(studio.ends(), book.ends()) == [0, 0]
    assert [(mac.home / "keys").read_text() for mac in (studio, book)] == ["{}", "{}"]


async def test_each_of_the_three_is_killed_and_nothing_is_lost(
    linked: tuple[Mac, Mac, Patient],
) -> None:
    studio, book, relay = linked

    # The relay, while both have something to say.
    relay.end(signal.SIGKILL)
    await studio.says("GOAL_SET", title="Write the thesis")
    await until(lambda: studio.page["state"] == "apart")
    await studio.comes_to(goal="Write the thesis")
    assert (await studio.does())["unsent"] > 0
    # The one with something to tell, and it still knows it afterwards.
    studio.is_killed()
    await asyncio.gather(relay.start(), studio.begins())
    await book.comes_to(goal="Write the thesis")
    await studio.comes_to(connected=True, unsent=0)

    # The one that may speak just now. Its right to that outlives it, so nobody else has it.
    await studio.does(idle=0)
    await studio.comes_to(may=True)
    assert await studio.does(speaks=True) == [True, ""]
    studio.is_killed()
    await book.does(idle=40)
    assert (await book.does(speaks=True))[0] is False
    await book.says("PAUSE_ACT", kind="pause", minutes=30)
    await book.comes_to(paused=True, unsent=0)
    await studio.begins()
    await studio.comes_to(paused=True)
    assert (await studio.does())["marks"] == 1, "what it had said counts"

    # And both at once, with the relay.
    studio.is_killed()
    book.is_killed()
    relay.end(signal.SIGKILL)
    await asyncio.gather(relay.start(), studio.begins(), book.begins())
    for mac in (studio, book):
        await mac.comes_to(connected=True, paused=True, goal="Write the thesis", unsent=0, marks=1)
