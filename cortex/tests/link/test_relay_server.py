"""The relay as a program: at its door, on its disk, and when things go wrong.

The last tests run it in a process of its own, with real Macs, and kill it. With
``CORTEX_RELAY_WRANGLER=1`` they run once more against the Worker, under
``wrangler dev`` on this machine; that needs ``npm ci`` in ``relay/cloudflare``.
"""

from __future__ import annotations

import ast
import asyncio
import configparser
import contextlib
import errno
import json
import os
import plistlib
import re
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import tomllib
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import ServerConnection
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.frames import Frame, Opcode
from websockets.http11 import Request

from cortex.link import server as program
from cortex.link import wire
from cortex.link.chain import NO_ENTRY, Entry
from cortex.link.envelope import Identity, encode, new_id
from cortex.link.meeting import MAX_LETTER_CHARS
from cortex.link.node import Node
from cortex.link.outcome import Instant, Outcome, Trouble
from cortex.link.relay import FLOOR_MS, HEAD_MS, Page, greeting
from cortex.link.roster import found
from cortex.link.server import Clock, FolderInUse, Line, Meter, Records, Server, Settings
from cortex.link.shared import Shared
from cortex.link.stamps import Stamp
from cortex.tests.link.driver import (
    DOOR_KEY,
    ROOT,
    Mac,
    Program,
    Worker,
    agree,
    dial,
    introduce,
    until,
)


@dataclass
class Running:
    """A relay in this very process, and what it wrote in its log."""

    server: Server
    url: str
    log: list[dict[str, Any]] = field(default_factory=list)

    def reasons(self) -> dict[str, int]:
        self.server._write_minute()
        return {
            name: number
            for line in self.log if line["event"] == "minute"
            for name, number in line.items() if ":" in name
        }


@contextlib.asynccontextmanager
async def relay(folder: Path, **settings: Any) -> AsyncIterator[Running]:
    log: list[dict[str, Any]] = []
    server = Server(
        Settings(folder, **{"port": 0, "door_key": DOOR_KEY, **settings}),
        log=lambda event, **facts: log.append({"event": event, **facts}),
    )
    async with server.running() as port:
        yield Running(server, f"ws://127.0.0.1:{port}", log)


def as_guest(place: str) -> connect:
    """A guest does not know the door key yet."""

    return dial(f"{place}?as=guest", door="")


async def ask(url: str, *, method: str = "GET", **headers: str) -> tuple[int, str]:
    """An ordinary request, as a browser or a scanner sends it."""

    address, _, path = url.removeprefix("ws://").partition("/")
    host, port = address.split(":")
    reader, writer = await asyncio.open_connection(host, int(port))
    lines = [f"{method} /{path} HTTP/1.1", f"Host: {address}"]
    lines += [f"{name.replace('_', '-')}: {value}" for name, value in headers.items()]
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
    head, _, body = (await reader.read()).decode().partition("\r\n\r\n")
    writer.close()
    return int(head.split()[1]), body


async def turned_away(url: str, **more: Any) -> tuple[int, str]:
    with pytest.raises(InvalidStatus) as refusal:
        async with dial(url, **more):
            pass
    response = refusal.value.response
    return response.status_code, (response.body or b"").decode().strip()


async def goodbye(socket: ClientConnection) -> tuple[int, str]:
    """How the relay ended a connection. Letters that came before are skipped."""

    with contextlib.suppress(ConnectionClosed):
        while True:
            await asyncio.wait_for(socket.recv(), 20)
    return int(socket.close_code or 0), socket.close_reason or ""


async def hear(socket: ClientConnection, op: str) -> dict[str, Any]:
    """The next letter of one kind."""

    while True:
        letter = wire.unpack(str(await asyncio.wait_for(socket.recv(), 20)))
        if letter["op"] == op:
            return letter


async def begin(socket: ClientConnection, space: str, who: Identity) -> dict[str, Any]:
    """Found a link, or say hello to it as its founder."""

    asked = await hear(socket, "prove")
    proof = encode(who.sign("hello", greeting(space, asked["nonce"], asked["audience"])))
    letter = {"op": "found", "statement": found(who), "proof": proof, "token": 0}
    await socket.send(wire.pack(letter))
    return await hear(socket, "welcome")


def an_entry(who: Identity, space: str, sealed: bytes = b"sealed", **more: Any) -> dict[str, Any]:
    made = {"seq": 1, "previous": NO_ENTRY, **more}
    entry = Entry(space, who.mac, at=Stamp(1, 0, who.mac), epoch=1, sealed=sealed, **made)
    return entry.signed_by(who).to_json()


# -- at the door ------------------------------------------------------------


async def test_it_says_what_it_is_and_serves_nothing_else(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        status, body = await ask(f"{running.url}/")
        assert status == 200 and body == program.SENTENCE and body.count("\n") == 1
        for path in (
            "", "?a", "health", "v1/link/", f"v1/link/{'G' * 32}", f"v1/link/{'a' * 33}", f"v1/link/{'a' * 32}/",
            f"v1/meet/{'a' * 32}", f"v1/meet/{'a' * 32}?as=spy", f"v1/meet/{'a' * 32}?as=host&x=1",
        ):
            method = "GET" if path else "POST"
            assert (await ask(f"{running.url}/{path}", method=method))[0] == 404, path
        # This is how a person finds out whether a Mac would get in.
        link, key = f"{running.url}/v1/link/{'a' * 32}", f"Bearer {DOOR_KEY}"
        assert (await ask(link))[0] == 401
        assert (await ask(link, Authorization=key))[0] == 426


async def test_a_door_key_keeps_strangers_out_before_anything_is_read(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:

        async def nobody_reads(*_: Any) -> Any:
            raise AssertionError("the records were touched for a stranger")

        running.server.on_disk, on_disk = nobody_reads, running.server.on_disk  # type: ignore[method-assign,assignment]
        link, meet = f"{running.url}/v1/link/{new_id()}", f"{running.url}/v1/meet/{new_id()}"
        for door in ("", "wrong", DOOR_KEY + "x", DOOR_KEY[:-1], "é"):
            for url in (link, f"{meet}?as=host"):
                assert (await turned_away(url, door=door)) == (401, "door key needed")
        # A guest does not know the key yet, and needs somebody who does.
        assert await turned_away(f"{meet}?as=guest", door="") == (404, "nobody there")
        running.server.on_disk = on_disk  # type: ignore[method-assign]
        async with dial(link) as socket:
            assert (await hear(socket, "prove"))["v"] == 1
        async with dial(f"{meet}?as=host"), as_guest(meet):
            pass
        assert running.reasons()["refused: door key needed"] == 10


async def test_only_who_may_come_in_uses_up_the_visits_of_an_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page that is open in a browser there, or a neighbour behind the same address,
    must not keep the Macs out."""

    monkeypatch.setattr(program, "VISITS_A_MINUTE", 3)
    async with relay(tmp_path, name="relay.example") as running:
        path = f"/v1/link/{new_id()}"
        host, port = running.url.removeprefix("ws://").split(":")

        def knock(path: str = path, name: str = "relay.example", **more: Any) -> connect:
            return dial(f"ws://{name}{path}", host=host, port=int(port), **more)

        async def refusal(**more: Any) -> int:
            with pytest.raises(InvalidStatus) as refused:
                async with knock(**more):
                    pass
            return refused.value.response.status_code

        for _ in range(4):
            assert await refusal(origin="https://example.org") == 403
            assert await refusal(door="a key that somebody made up") == 401
            assert await refusal(path=f"/v1/meet/{new_id()}?as=guest", door="") == 404
            assert await refusal(name="relay.false") == 421
        for _ in range(3):
            async with knock() as mac:
                await hear(mac, "prove")
        assert await refusal() == 429


async def test_a_web_page_gets_nowhere(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{new_id()}"
        assert (await turned_away(url, origin="https://example.org"))[0] == 403


async def test_a_greeting_cannot_be_passed_on_from_another_relay(tmp_path: Path) -> None:
    """A false relay could show a Mac the challenge it was given here itself.

    The Mac signs for the address it dialled. So the false relay has to ask for
    that address here, and a relay that knows its own name turns it away.
    """

    async with relay(tmp_path, name="relay.example") as running:
        url = f"{running.url}/v1/link/{new_id()}"
        assert (await turned_away(url))[0] == 421
        host, port = running.url.removeprefix("ws://").split(":")
        async with dial("ws://Relay.Example" + url[len(running.url):], host=host, port=int(port)) as socket:
            assert (await hear(socket, "prove"))["audience"] == "relay.example"


async def test_one_address_can_only_ask_for_so_much(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "VISITS_A_MINUTE", 6)
    monkeypatch.setattr(program, "LINES_AN_ADDRESS", 2)
    monkeypatch.setattr(program, "LINES", 3)
    async with relay(tmp_path) as running:

        def visit(address: str) -> Any:
            # Behind a proxy on the same machine. Only what it adds itself counts.
            headers = {"X-Forwarded-For": f"9.9.9.9, {address}"}
            return dial(f"{running.url}/v1/link/{new_id()}", headers=headers)

        async def refusal(address: str) -> int:
            with pytest.raises(InvalidStatus) as refused:
                async with visit(address):
                    pass
            return refused.value.response.status_code

        async with visit("1.1.1.1"), visit("1.1.1.1"):
            assert await refusal("1.1.1.1") == 429  # a third connection
            async with visit("2001:db8::1"):
                assert await refusal("2.2.2.2") == 503  # a fourth one altogether
        for number in range(5):
            async with visit(f"2001:db8::{number:x}:1"):
                pass
        assert await refusal("2001:db8::ffff") == 429  # a seventh visit from one home
        async with visit("2001:db8:0:1::1"):
            pass


@pytest.mark.parametrize(
    ("peer", "passed_on", "counted"),
    [
        ("9.9.9.9", None, "9.9.9.9"),
        ("9.9.9.9", "1.1.1.1", "9.9.9.9"),  # no proxy of ours, so that is only a claim
        ("127.0.0.1", None, "127.0.0.1"),
        ("::1", "8.8.8.8, 1.1.1.1", "1.1.1.1"),
        ("127.0.0.1", "nonsense", "127.0.0.1"),
        ("127.0.0.1", "2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("::ffff:9.9.9.9", None, "::ffff:9.9.9.9"),
    ],
)
def test_a_visit_is_counted_against_whoever_really_came(
    peer: str, passed_on: str | None, counted: str
) -> None:
    headers = Headers({} if passed_on is None else {"X-Forwarded-For": passed_on})
    visitor = cast(ServerConnection, SimpleNamespace(remote_address=(peer, 5)))
    assert program._address(visitor, Request("/", headers)) == counted


class ShortMinutes:
    """A minute takes a fifth of a second."""

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)

    def monotonic(self) -> float:
        return time.monotonic() * 300


def test_whoever_asked_too_often_may_ask_again_a_minute_later(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = SimpleNamespace(now=100.0)
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(program, "time", clock)
    meter = Meter(2)
    assert [meter.allows() for _ in range(3)] == [True, True, False]
    clock.now += 59.9
    assert not meter.allows() and not meter.idle
    clock.now += 0.1
    assert meter.idle and meter.allows()


async def test_an_address_is_known_for_as_long_as_it_counts_and_no_longer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "LOOK_AROUND_S", 0.05)
    monkeypatch.setattr(program, "VISITS_A_MINUTE", 1)
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{new_id()}"
        async with dial(url):
            pass
        await asyncio.sleep(0.2)
        assert await turned_away(url) == (429, "too many visits"), "its visit is forgotten"
        monkeypatch.setattr(program, "time", ShortMinutes())
        async with dial(url):
            await asyncio.sleep(0.5)
            assert list(running.server._homes) == ["127.0.0.1"], "its connections are not counted"
        await until(lambda: not running.server._homes, within=3)


async def test_an_error_at_the_door_is_logged_without_its_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with relay(tmp_path) as running:

        def broken(*_: Any) -> None:
            raise KeyError("something about a person")

        monkeypatch.setattr(running.server, "_knows_the_key", broken)
        assert (await turned_away(f"{running.url}/v1/link/{new_id()}"))[0] == 500
        [trouble] = [line for line in running.log if line["event"] == "trouble"]
        assert trouble["what"] == "KeyError" and trouble["where"].endswith(" broken")
        assert "person" not in str(running.log)


# -- what is said inside ----------------------------------------------------


@pytest.mark.parametrize("said", ["", "[]", '{"op": "floor"}', '{"n":1.0}', '{"a":"é"}', b"{}"])
async def test_whatever_is_not_a_letter_ends_the_connection(tmp_path: Path, said: Any) -> None:
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{new_id()}") as socket:
        await socket.send(said)
        assert await goodbye(socket) == (1007, "not a letter")


def word(chars: int) -> str:
    """A letter of this length that says nothing anybody understands."""

    return '{"op":"' + "x" * (chars - 9) + '"}'


async def test_the_longest_letter_is_read_and_a_longer_one_is_not(tmp_path: Path) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        await begin(mac, space, who)
        await mac.send(word(wire.MAX_FRAME_CHARS))
        assert (await hear(mac, "refused"))["why"] == "unknown"
        await mac.send(word(wire.MAX_FRAME_CHARS + 1))
        assert (await goodbye(mac))[0] == 1009


async def test_who_has_not_said_who_they_are_is_heard_for_a_few_lines(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        for chars, end in ((4 * 1024, (1000, "")), (4 * 1024 + 1, (1009, "too long"))):
            async with dial(f"{running.url}/v1/link/{new_id()}") as stranger:
                await stranger.send(word(chars))
                assert await goodbye(stranger) == end


@pytest.mark.to_the_moment
def test_no_letter_takes_long_to_refuse() -> None:
    """While one is read nobody else is heard, on any link."""

    room = wire.MAX_FRAME_CHARS - 20
    slow = ["[]", "{}", "[[[[[[[[[[[[]]]]]]]]]]]]", "1", '""']
    letters = ['{"a":[' + ",".join([part] * (room // (len(part) + 1))) + "]}" for part in slow]
    began = time.thread_time()
    for text in [*letters, "[" * room, "," * room]:
        with pytest.raises(program.HungUp, match="not a letter"):
            program.read(text)
    assert time.thread_time() - began < 0.1

    used = [[1, 60_000 * number] for number in range(64)]
    share = {"op": "share", "used": used, "since": [1, 0, "a"], "n": 1, "want": 1, "limit": 1}
    assert program.read(wire.pack(share)) == share


async def test_a_letter_may_come_in_pieces_but_not_in_any_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Something on the way may cut it up. Each piece takes room, even an empty one."""

    monkeypatch.setattr(program, "MOST_PIECES", 5)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        await begin(mac, space, who)
        for _ in range(3):
            await mac.send(['{"op"', ":", "", '"sing"}'])
            assert (await hear(mac, "refused"))["why"] == "unknown"
        mac.transport.write(frames(Opcode.TEXT, b"{", fin=False) + frames(Opcode.CONT, fin=False, times=5))
        assert await goodbye(mac) == (1008, "too much at once")


def frames(opcode: Opcode, content: bytes = b"", *, fin: bool = True, times: int = 1) -> bytes:
    """What a client that does as it likes may put on the wire."""

    return Frame(opcode, content, fin).serialize(mask=True) * times


@pytest.mark.to_the_moment
async def test_pings_count_like_letters(tmp_path: Path) -> None:
    """Forty thousand of them fit into what is read at once, and each wants an answer."""

    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{new_id()}") as mac:
        await hear(mac, "prove")
        began = time.thread_time()
        mac.transport.write(frames(Opcode.PING, times=40_000))
        assert await goodbye(mac) == (1008, "too much at once")
        assert time.thread_time() - began < 0.25
        await until(lambda: not running.server._lines)
        assert running.reasons()["closed: too much at once"] == 1


async def test_who_does_not_read_the_answers_to_pings_is_noticed_as_well(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "PONG_S", 0.3)
    monkeypatch.setattr(program, "OWN_LETTERS", 1 << 30)
    async with relay(tmp_path) as running:
        mac = await dial(f"{running.url}/v1/link/{new_id()}")
        mac.transport.pause_reading()
        mac.transport.write(frames(Opcode.PING, b"x" * 125, times=50_000))  # more than the network holds
        await until(lambda: not running.server._lines, within=8)
        assert running.reasons()["closed: did not read"] == 1
        mac.transport.abort()


async def test_who_does_not_hang_up_when_told_to_is_cut_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "STOP_S", 0.3)
    async with relay(tmp_path) as running:
        mac = await dial(f"{running.url}/v1/link/{new_id()}")
        await hear(mac, "prove")
        mac.transport.pause_reading()  # so it hears no goodbye
        mac.transport.write(frames(Opcode.PING, times=4_000))
        await until(lambda: not running.server._lines, within=3)
        mac.transport.abort()


async def test_a_mac_that_reads_slowly_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "PONG_S", 1)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        await begin(mac, space, who)
        [line] = running.server._lines.values()
        fill_the_network(line)
        await asyncio.sleep(0.5)
        for _ in range(7):
            assert len(str(await mac.recv())) == 1_000_000
        await asyncio.sleep(1)
        await mac.send(wire.pack({"op": "floor", "idle_ms": 0, "n": 1}))
        assert (await hear(mac, "floor"))["holder"] == who.mac


async def test_whoever_says_nothing_has_to_go(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(program, "HELLO_MS", 400)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{space}"
        async with dial(url) as mac, dial(url) as silent:
            await begin(mac, space, who)
            assert await goodbye(silent) == (1008, "said nothing")
            await asyncio.sleep(0.5)
            await mac.send(wire.pack({"op": "floor", "idle_ms": 0, "n": 1}))
            assert (await hear(mac, "floor"))["holder"] == who.mac


@pytest.mark.parametrize("limit", [{"LETTERS_A_MINUTE": 30}, {"CHARS_A_MINUTE": 15_000}])
async def test_a_mac_with_very_much_to_say_gets_it_said_in_several_visits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: dict[str, int]
) -> None:
    monkeypatch.setattr(program, "time", ShortMinutes())
    monkeypatch.setattr(program, "OWN_LETTERS", 3)
    monkeypatch.setattr(program, "OWN_CHARS", 2_000)
    for name, most in limit.items():
        monkeypatch.setattr(program, name, most)
    async with relay(tmp_path) as running:
        mac = Mac.founder(running.url)
        async with mac.running():
            await until(lambda: mac.node.connection == "up")
            for number in range(70):
                await mac.write(f"one of very many {number}")
            await until(lambda: mac.node.connection == "up" and not mac.node.unsent)
        assert running.reasons()["closed: too much at once"] >= 1
        kept = await running.server.on_disk(running.server.records.load, mac.space)
        assert kept[f"tip/{mac.identity.mac}"][0] == mac.confirmed > 0


async def test_everybody_at_one_address_shares_what_may_be_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise thirty connections could say thirty times as much, and all others wait."""

    monkeypatch.setattr(program, "OWN_LETTERS", 3)
    monkeypatch.setattr(program, "LETTERS_A_MINUTE", 10)
    async with relay(tmp_path) as running:

        @contextlib.asynccontextmanager
        async def somebody(address: str) -> AsyncIterator[ClientConnection]:
            space, headers = new_id(), {"X-Forwarded-For": address}
            async with dial(f"{running.url}/v1/link/{space}", headers=headers) as mac:
                await begin(mac, space, Identity.create())  # this is one letter
                yield mac

        async def ask_for_the_floor(mac: ClientConnection, times: int) -> None:
            for number in range(1, times + 1):
                await mac.send(wire.pack({"op": "floor", "idle_ms": 0, "n": number}))
                assert (await hear(mac, "floor"))["n"] == number

        async with somebody("1.1.1.1") as one, somebody("1.1.1.1") as other:
            await ask_for_the_floor(one, 2 + 6)
            await ask_for_the_floor(other, 2 + 4)
            await one.send(wire.pack({"op": "floor", "idle_ms": 0, "n": 9}))
            assert await goodbye(one) == (1008, "too much at once")
            # Who says little is heard all the same, and so is everybody elsewhere.
            async with somebody("1.1.1.1") as quiet, somebody("2.2.2.2") as elsewhere:
                await ask_for_the_floor(quiet, 2)
                await ask_for_the_floor(elsewhere, 2 + 10)


async def test_a_flood_waits_in_the_network_and_not_in_memory(tmp_path: Path) -> None:
    longest, space = word(wire.MAX_FRAME_CHARS), new_id()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        await begin(mac, space, Identity.create())
        [link] = running.server._links.values()
        taken = 0
        async with link._turn:  # it is busy with something else
            with pytest.raises(TimeoutError):
                while taken < 40:
                    async with asyncio.timeout(0.5):
                        await mac.send(longest)
                    taken += 1
        assert taken < 18, "it takes in more than one letter at a time"


async def test_a_newer_connection_of_a_mac_replaces_the_older_one(tmp_path: Path) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{space}"
        async with dial(url) as old, dial(url) as new:
            await begin(old, space, who)
            await begin(new, space, who)
            assert await goodbye(old) == (1000, "")


async def test_a_goodbye_does_not_wait_behind_letters_that_nobody_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lid was closed in the middle of a page. The Mac wakes and dials again."""

    monkeypatch.setattr(program, "STOP_S", 0.3)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{space}"
        asleep = await dial(url)
        await begin(asleep, space, who)
        [line] = running.server._lines.values()
        fill_the_network(line)
        await asyncio.sleep(0.1)
        async with dial(url) as awake:
            await begin(awake, space, who)
            await until(lambda: line.name not in running.server._lines, within=3)
        asleep.transport.abort()


async def test_a_mac_that_fell_silent_is_noticed_although_letters_wait_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The library's pings wait behind them, so it would be 'here' until TCP gives up."""

    monkeypatch.setattr(program, "PONG_S", 0.5)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        asleep = await dial(f"{running.url}/v1/link/{space}")
        await begin(asleep, space, who)
        [line] = running.server._lines.values()
        fill_the_network(line)
        await until(lambda: not running.server._links, within=5)
        assert running.reasons()["closed: did not read"] == 1
        asleep.transport.abort()


def fill_the_network(line: Line) -> None:
    """Post more than a connection takes in by itself, and less than would cut it off."""

    for _ in range(7):
        line.post("x" * 1_000_000)


async def test_a_mac_that_does_not_read_holds_nobody_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its lid was closed, and its connection looks alive for a long time."""

    monkeypatch.setattr(program, "UNREAD_CHARS", 1_000_000)

    def much(node: Node, now: Instant) -> Outcome:
        session = {"ended_at": now.wall_ms, "text": os.urandom(60_000).hex()}
        return node.share(Shared(sessions={new_id(): session}), now)

    async with relay(tmp_path) as running:
        book = Mac.founder(running.url)
        async with book.running():
            await until(lambda: book.node.connection == "up")
            studio, sleeper = await introduce(book), await introduce(book)
            async with studio.running(), sleeper.running():
                await agree(book, studio, sleeper)
                async with sleeper.asleep():
                    for _ in range(100):  # far more than all buffers on the way can hold
                        await book.do(much)
                        await agree(book, studio)
                        if "closed: did not read" in running.reasons():
                            break
                    else:
                        raise AssertionError("letters are piling up for somebody who sleeps")
                await agree(book, studio, sleeper)


# -- the disk ---------------------------------------------------------------


async def test_nobody_hears_of_what_was_not_kept(tmp_path: Path) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}"):
        # The other connection keeps the link in memory.
        url = f"{running.url}/v1/link/{space}"
        async with dial(url) as mac:
            await begin(mac, space, who)
            keep, running.server.records.keep = running.server.records.keep, _disk_full  # type: ignore[method-assign]
            await mac.send(wire.pack({"op": "append", "entry": an_entry(who, space)}))
            with pytest.raises(ConnectionClosed):
                await hear(mac, "kept")
            assert mac.close_code == 1011
            running.server.records.keep = keep  # type: ignore[method-assign]
        # The relay forgot it as well, instead of counting on what only it knew.
        async with dial(url) as mac:
            assert (await begin(mac, space, who))["tips"] == {}
            await mac.send(wire.pack({"op": "append", "entry": an_entry(who, space)}))
            assert (await hear(mac, "kept"))["seq"] == 1
        [trouble] = [line for line in running.log if line["event"] == "trouble"]
        assert trouble["what"] == "OperationalError" and "_disk_full" in trouble["where"]


def _disk_full(*_: Any) -> None:
    raise sqlite3.OperationalError("database or disk is full")


class NoRoom:
    """The log, on a disk that is full."""

    def write(self, _: str) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    def flush(self) -> None:
        self.write("")


async def test_a_disk_that_was_full_for_a_while_locks_nobody_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The records and the log are on the same one. Each visit fails, and cannot be told."""

    monkeypatch.setattr(program, "LOOK_AROUND_S", 0.05)
    monkeypatch.setattr(program, "LINES_AN_ADDRESS", 3)
    space, who = new_id(), Identity.create()
    server = Server(Settings(tmp_path, port=0, door_key=DOOR_KEY))
    async with server.running() as port:
        url = f"ws://127.0.0.1:{port}/v1/link/{space}"
        with monkeypatch.context() as full:
            full.setattr(server.records, "keep", _disk_full)
            full.setattr(server.records, "forget", _disk_full)
            full.setattr(sys, "stderr", NoRoom())
            for _ in range(5):
                async with dial(url) as mac:
                    with pytest.raises(ConnectionClosed):
                        await begin(mac, space, who)
                    assert (mac.close_code, mac.close_reason) == (1011, "something went wrong here")
            await asyncio.sleep(0.2)  # somebody looks around meanwhile, and wants to write as well
        capsys.readouterr()
        async with dial(url) as mac:
            await begin(mac, space, who)
        said = ""
        async with asyncio.timeout(5):
            while '"event": "minute"' not in said:
                await asyncio.sleep(0.05)
                said += capsys.readouterr().err


async def test_the_same_trouble_is_written_down_once_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The log is on the disk that is full."""

    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        monkeypatch.setattr(running.server.records, "keep", _disk_full)
        for _ in range(4):
            async with dial(f"{running.url}/v1/link/{space}") as mac:
                with pytest.raises(ConnectionClosed):
                    await begin(mac, space, who)
        [trouble] = [line for line in running.log if line["event"] == "trouble"]
        assert trouble["what"] == "OperationalError" and "_disk_full" in trouble["where"]
        assert running.reasons()[f"trouble: OperationalError at {trouble['where']}"] == 4


def test_trouble_is_called_by_a_name_that_helps_whoever_runs_the_relay() -> None:
    with contextlib.closing(sqlite3.connect(":memory:")) as db, pytest.raises(sqlite3.Error) as full:
        db.execute("PRAGMA max_page_count = 1")
        db.execute("CREATE TABLE something (about, a, person)")
    with pytest.raises(OSError) as gone:
        Path("/nowhere/a person").read_text()
    said = [program._what_and_where(error.value)[0] for error in (full, gone)]
    assert said == ["OperationalError SQLITE_FULL", "FileNotFoundError ENOENT"]


def readable(folder: Path, boxes: list[str]) -> int:
    """Of how many boxes at least a piece can be read in the files of a relay."""

    raw = b"".join(file.read_bytes() for file in folder.iterdir())
    pieces = [[box[at : at + 100].encode() for at in range(0, len(box) - 99, 100)] for box in boxes]
    return sum(any(piece in raw for piece in of_one) for of_one in pieces)


async def test_what_the_relay_has_dropped_cannot_be_read_on_its_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sealed or not: a Mac that was unlinked still has the old keys."""

    monkeypatch.setattr(program, "LOOK_AROUND_S", 0.05)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:

        async def append(**more: Any) -> dict[str, Any]:
            entry = an_entry(who, space, **more)
            await mac.send(wire.pack({"op": "append", "entry": entry}))
            assert (await hear(mac, "kept"))["seq"] == entry["seq"]
            return entry

        await begin(mac, space, who)
        last = await append(sealed=os.urandom(900))
        dropped = [last]
        for seq in range(2, 21):
            last = await append(sealed=os.urandom(900), seq=seq, previous=Entry.from_json(last).digest)
            dropped.append(last)
        boxes = [entry["box"] for entry in dropped]
        assert readable(tmp_path, boxes) == 20
        # Everybody has read a summary of them. So nobody needs them any more.
        await append(seq=21, previous=Entry.from_json(last).digest, covers={who.mac: 20})
        await until(lambda: not readable(tmp_path, boxes), within=5)
    assert not readable(tmp_path, boxes)


def test_somebody_who_reads_the_file_for_long_holds_nobody_up(tmp_path: Path) -> None:
    """To take a copy, for example. What was dropped is erased when they have finished."""

    records, secret = Records(tmp_path), "x" * 200
    records.keep("a", {"one": wire.pack({"box": secret})})
    with contextlib.closing(sqlite3.connect(tmp_path / "relay.sqlite3", isolation_level=None)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM records").fetchall()
        records.keep("a", {"one": None})
        began = time.monotonic()
        records.forget()
        assert time.monotonic() - began < 1 and readable(tmp_path, [secret])
        reader.execute("ROLLBACK")
    records.forget()
    assert not readable(tmp_path, [secret])
    records.close()


@pytest.mark.to_the_moment
async def test_a_slow_disk_holds_up_no_other_connection(tmp_path: Path) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        keep = running.server.records.keep

        def slowly(*args: Any) -> None:
            time.sleep(1.5)
            keep(*args)

        async with dial(f"{running.url}/v1/link/{space}") as mac:
            await begin(mac, space, who)
            running.server.records.keep = slowly  # type: ignore[method-assign]
            await mac.send(wire.pack({"op": "append", "entry": an_entry(who, space)}))
            await asyncio.sleep(0.1)
            began = time.monotonic()
            assert (await ask(f"{running.url}/"))[0] == 200
            meet = f"{running.url}/v1/meet/{new_id()}"
            async with dial(f"{meet}?as=host") as host, as_guest(meet) as guest:
                await guest.send(wire.pack({"op": "letter", "box": "hello"}))
                assert (await hear(host, "letter"))["box"] == "hello"
            assert time.monotonic() - began < 1.2, "somebody waited for a disk that is not theirs"
            assert (await hear(mac, "kept"))["seq"] == 1


async def test_strangers_leave_nothing_behind(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        for _ in range(3):
            space, who = new_id(), Identity.create()
            async with dial(f"{running.url}/v1/link/{space}") as socket:
                asked = await hear(socket, "prove")
                proof = encode(who.sign("hello", greeting(space, asked["nonce"], asked["audience"])))
                letter = {"op": "hello", "mac": who.mac, "proof": proof, "token": 0}
                await socket.send(wire.pack(letter))
                assert (await hear(socket, "refused"))["why"] == "not linked"
        assert not running.server._links and not running.server.watched
    with contextlib.closing(sqlite3.connect(tmp_path / "relay.sqlite3")) as db:
        assert db.execute("SELECT count(*) FROM records").fetchone() == (0,)


async def test_a_link_that_ended_leaves_nothing_behind_either(tmp_path: Path) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{space}"
        async with dial(url) as late, dial(url) as mac:
            asked = await hear(late, "prove")
            await begin(mac, space, who)
            await mac.send(wire.pack({"op": "append", "entry": an_entry(who, space)}))
            await mac.send(wire.pack({"op": "end"}))
            assert await hear(mac, "ended") and await goodbye(mac) == (1000, "")
            proof = encode(who.sign("hello", greeting(space, asked["nonce"], asked["audience"])))
            letter = {"op": "hello", "mac": who.mac, "proof": proof, "token": 0}
            await late.send(wire.pack(letter))
            assert (await hear(late, "refused"))["why"] == "not linked"
        assert not running.server.watched
    with contextlib.closing(sqlite3.connect(tmp_path / "relay.sqlite3")) as db:
        assert db.execute("SELECT count(*) FROM records").fetchone() == (0,)


def test_records_are_written_together_or_not_at_all(tmp_path: Path) -> None:
    records = Records(tmp_path)
    records.keep("a", {"one": "1", "two": "2"})
    with pytest.raises(sqlite3.Error):
        records.keep("a", {"one": None, "three": "3", "four": object()})  # type: ignore[dict-item]
    assert records.load("a") == {"one": 1, "two": 2} and records.load("b") == {}
    records.keep("a", {"one": None, "two": "22"})
    assert records.load("a") == {"two": 22}
    records.keep("a", {"entry/m/0000000001": "3"})
    assert records.load("a") == {"two": 22}, "a relay never needs the entries themselves"
    records.close()


def test_two_relays_never_share_a_folder(tmp_path: Path) -> None:
    first = Records(tmp_path)
    with pytest.raises(FolderInUse):
        Records(tmp_path)
    first.close()
    Records(tmp_path).close()


def test_every_commit_reaches_the_disk(tmp_path: Path) -> None:
    records = Records(tmp_path)
    asked = ("journal_mode", "synchronous", "fullfsync")
    assert [records._db.execute(f"PRAGMA {name}").fetchone()[0] for name in asked] == ["wal", 2, 1]
    records.close()


def test_pages_come_from_the_disk_as_the_contract_has_them(tmp_path: Path) -> None:
    """The stories of ``contracts/link``, with their records in SQLite."""

    from cortex.tests.link import test_relay_vectors as vectors

    records = Records(tmp_path)

    class Shelf:
        def __init__(self, space: str) -> None:
            self.space = space

        def load(self) -> dict[str, Any]:
            return records.load(self.space)

        def keep(self, changes: dict[str, Any]) -> None:
            written = {k: None if v is None else wire.pack(v) for k, v in changes.items()}
            records.keep(self.space, written)

        def page(self, page: Page) -> str | None:
            return records.page(self.space, page)

        def everything(self) -> dict[str, Any]:
            rows = records._db.execute("SELECT key, value FROM records WHERE space = ?", (self.space,))
            return {key: json.loads(value) for key, value in rows}

    for number, story in enumerate(vectors.CONTRACT["relay"]):
        vectors.tell(story, Shelf(f"{number:032x}"))
    records.close()


# -- time -------------------------------------------------------------------


def test_correcting_the_clock_of_the_machine_ends_no_grant(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    before = clock.now()
    monkeypatch.setattr(time, "time_ns", lambda: 0)
    assert 0 <= clock.now() - before < 5_000


class Travelling(Clock):
    """A clock that can be sent ahead."""

    ahead = 0

    def now(self) -> int:
        return super().now() + self.ahead


async def take_the_floor(mac: ClientConnection) -> None:
    await mac.send(wire.pack({"op": "floor", "idle_ms": 0, "n": 1}))
    assert (await hear(mac, "floor"))["holder"] is not None


async def test_only_time_that_somebody_counted_ends_a_grant(tmp_path: Path) -> None:
    """The relay forgets a link that nobody uses, and may itself be switched off."""

    space, who = new_id(), Identity.create()

    async def holder(running: Running) -> str | None:
        async with dial(f"{running.url}/v1/link/{space}") as mac:
            welcome = await begin(mac, space, who)
        await until(lambda: not running.server._links)
        found: str | None = welcome["floor"]["holder"]
        return found

    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        await begin(mac, space, who)
        await take_the_floor(mac)
    async with relay(tmp_path) as running:
        clock = running.server.clock = Travelling()
        clock.ahead += 10 * FLOOR_MS
        assert await holder(running) == who.mac, "nobody knows how long the relay was off"
        clock.ahead += 10 * FLOOR_MS
        assert await holder(running) is None, "it was forgotten, but the relay went on counting"


@pytest.mark.parametrize("stays", [True, False], ids=["the Mac stays connected", "nobody is there"])
async def test_where_somebody_left_off_lies_here_for_one_day(tmp_path: Path, stays: bool) -> None:
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running, dial(f"{running.url}/v1/link/{space}") as mac:
        server = running.server
        clock = server.clock = Travelling()
        server._compare_clocks = lambda: None  # type: ignore[method-assign]
        await begin(mac, space, who)
        await take_the_floor(mac)
        offer = {"op": "head", "mac": who.mac, "token": 1, "epoch": 1, "box": "aa", "sig": "bb"}
        await mac.send(wire.pack(offer))
        while await server.on_disk(server.records.old_offers, clock.now()) != [space]:
            await asyncio.sleep(0.001)
        if not stays:
            await mac.close()
            await until(lambda: not server._links)
        for passes, lies_there in ((HEAD_MS - 60_000, True), (60_000, False)):
            clock.ahead += passes
            await server._look_around()
            assert ("head" in await server.on_disk(server.records.load, space)) is lies_there
        if stays:
            assert server._links[space]._relay is None, "and what is in memory is built again"
        async with dial(f"{running.url}/v1/link/{space}") as again:
            assert (await begin(again, space, who))["head"] is None


class Machine:
    """A computer whose clock is wrong until somebody sets it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, behind_s: int) -> None:
        self.behind_s = behind_s
        monkeypatch.setattr(program, "time", self)
        monkeypatch.setattr(program, "LOOK_AROUND_S", 0.05)

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)

    def time_ns(self) -> int:
        return time.time_ns() - self.behind_s * 1_000_000_000


@pytest.mark.parametrize("behind_s", [3_600, -3_600])
async def test_a_relay_that_began_with_a_wrong_clock_gets_to_work_once_it_is_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, behind_s: int
) -> None:
    machine = Machine(monkeypatch, behind_s=behind_s)
    async with relay(tmp_path) as running:
        mac = Mac.founder(running.url)
        await mac.write("something the others should know")
        async with mac.running():
            await until(lambda: mac.node.connection == "up")
            assert [news.what for news in mac.news if isinstance(news, Trouble)] == ["clocks disagree"]
            await asyncio.sleep(0.3)
            assert mac.node.unsent, "it was sent under a date that may be wrong"
            machine.behind_s = 0
            await until(lambda: not mac.node.unsent)
        [said] = [line for line in running.log if line["event"] == "clock was set"]
        assert abs(said["by_s"] - behind_s) <= 1


async def test_setting_the_clock_takes_the_floor_from_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its holder counts by a clock of its own, and nobody has set that one."""

    machine = Machine(monkeypatch, behind_s=3_600)
    space, who = new_id(), Identity.create()
    async with relay(tmp_path) as running:
        url = f"{running.url}/v1/link/{space}"
        async with dial(url) as mac:
            await begin(mac, space, who)
            await take_the_floor(mac)
            machine.behind_s = 0
            assert await goodbye(mac) == (1012, "the clock was set")
        async with dial(url) as mac:
            welcome = await begin(mac, space, who)
        assert abs(welcome["now"] - time.time_ns() // 1_000_000) < 10_000
        assert welcome["floor"]["holder"] == who.mac


# -- the first meeting ------------------------------------------------------


def letter(box: str) -> str:
    return wire.pack({"op": "letter", "box": box})


async def test_setting_the_clock_ends_no_meeting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A small server often learns what time it is a while after it was switched on."""

    machine = Machine(monkeypatch, behind_s=3_600)
    async with relay(tmp_path) as running:
        place = f"{running.url}/v1/meet/{new_id()}"
        async with dial(f"{place}?as=host") as host:
            machine.behind_s = 0
            await until(lambda: "clock was set" in [line["event"] for line in running.log])
            async with as_guest(place) as guest:
                await guest.send(letter("may I?"))
                assert (await hear(host, "letter"))["box"] == "may I?"


async def test_a_meeting_has_one_host_and_one_guest(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        place = f"{running.url}/v1/meet/{new_id()}"
        assert await turned_away(f"{place}?as=guest", door="") == (404, "nobody there")
        async with dial(f"{place}?as=host") as host:
            assert await turned_away(f"{place}?as=host") == (409, "taken")
            async with as_guest(place) as guest:
                assert await turned_away(f"{place}?as=guest", door="") == (409, "taken")
                await guest.send(letter("may I?"))
                assert (await hear(host, "letter"))["box"] == "may I?"
                # What was said before the goodbye still arrives before it.
                await host.send(letter("yes"))
                await host.close()
                assert (await hear(guest, "letter"))["box"] == "yes"
                assert await goodbye(guest) == (1000, "nobody there")
        await until(lambda: not running.server._meetings)
        assert await turned_away(f"{place}?as=guest", door="") == (404, "nobody there")


async def test_a_letter_that_reaches_nobody_is_not_lost_in_silence(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        place = f"{running.url}/v1/meet/{new_id()}"
        async with dial(f"{place}?as=host") as host:
            async with as_guest(place):
                pass
            await until(lambda: [len(m.lines) for m in running.server._meetings.values()] == [1])
            await host.send(letter("are you still there?"))
            assert await goodbye(host) == (1008, "nobody there")


async def test_a_meeting_passes_on_the_longest_letter_that_lets_a_mac_in(tmp_path: Path) -> None:
    async with relay(tmp_path) as running:
        place = f"{running.url}/v1/meet/{new_id()}"
        async with dial(f"{place}?as=host") as host, as_guest(place) as guest:
            await host.send(letter("x" * MAX_LETTER_CHARS))
            assert len((await hear(guest, "letter"))["box"]) == MAX_LETTER_CHARS
            await guest.send(letter("x" * (MAX_LETTER_CHARS + 1)))
            assert await goodbye(guest) == (1008, "refused")


async def test_a_code_works_for_ten_minutes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(program, "MEETING_MS", 300)
    async with relay(tmp_path) as running:
        place = f"{running.url}/v1/meet/{new_id()}"
        async with dial(f"{place}?as=host") as host, as_guest(place) as guest:
            assert (await goodbye(host), await goodbye(guest)) == ((1000, "over"), (1000, "over"))


# -- the program ------------------------------------------------------------


def test_the_program_needs_nothing_but_the_link_and_websockets() -> None:
    allowed = sys.stdlib_module_names | {"websockets"}
    for node in ast.walk(ast.parse(Path(program.__file__).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            names = [str(node.module)]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in allowed or name.startswith("cortex.link"), name


def test_options_come_from_the_command_line_or_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    key = tmp_path / "key"
    key.write_text(f"{DOOR_KEY}\n")
    settings = program.read_settings(["--data", "d", "--name", "Relay.Example", "--door-key-file", str(key)])
    assert settings == Settings(Path("d"), DOOR_KEY, name="relay.example")
    assert (settings.host, settings.port) == ("127.0.0.1", 9474)
    for name, value in (("DATA", "e"), ("HOST", "::"), ("PORT", "1"), ("DOOR_KEY_FILE", str(key))):
        monkeypatch.setenv(f"CORTEX_RELAY_{name}", value)
    assert program.read_settings([]) == Settings(Path("e"), DOOR_KEY, host="::", port=1)


@pytest.mark.parametrize("key", [None, "", "x" * 15, "one is the old one\nand one the new one", "é" * 20])
def test_it_opens_its_door_to_nobody_without_a_key_that_is_hard_to_guess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], key: str | None
) -> None:
    """Whoever is let in can fill the disk and the memory, although they can read nothing."""

    file = tmp_path / "key"
    if key is not None:
        file.write_text(key)
        monkeypatch.setenv("CORTEX_RELAY_DOOR_KEY_FILE", str(file))
    with pytest.raises(SystemExit):
        program.read_settings(["--data", "d"])
    assert "door key" in capsys.readouterr().err


async def test_it_stops_when_asked_and_its_log_names_nobody(tmp_path: Path) -> None:
    alone = Program(tmp_path)
    await alone.start()
    mac = Mac.founder(alone.url)
    async with mac.running():
        await until(lambda: mac.node.connection == "up")
        studio = await introduce(mac)
        await mac.write("a goal that nobody else may read")
        await until(lambda: not mac.node.unsent)
        code = await asyncio.to_thread(alone.end, signal.SIGTERM)
    assert code == 0
    text = alone.log.read_text()
    events = [json.loads(line) for line in text.splitlines()]
    assert [event["event"] for event in events] == ["started", "minute", "stopped"]
    assert all(isinstance(v, int) for name, v in events[1].items() if name not in ("at", "event"))
    for name in (mac.space, mac.identity.mac, studio.identity.mac, DOOR_KEY, "goal"):
        assert name not in text
    files = [tmp_path / "data", *(tmp_path / "data").iterdir()]
    assert not [path for path in files if path.stat().st_mode & 0o077], "others can look inside"
    kept = b"".join(path.read_bytes() for path in files[1:])
    assert mac.identity.mac.encode() in kept and b"goal" not in kept


async def test_it_does_not_wait_long_for_somebody_who_never_says_goodbye(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "STOP_S", 0.3)
    async with relay(tmp_path) as running:
        host, port = running.url.removeprefix("ws://").split(":")
        reader, writer = await asyncio.open_connection(host, int(port))
        lines = [
            f"GET /v1/link/{new_id()} HTTP/1.1", f"Host: {host}", "Upgrade: websocket",
            f"Authorization: Bearer {DOOR_KEY}",
            "Connection: Upgrade", "Sec-WebSocket-Version: 13",
            "Sec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==",
        ]
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        assert b" 101 " in await reader.readline()
        began = time.monotonic()
    assert time.monotonic() - began < 3
    writer.close()


async def test_nor_for_somebody_who_never_says_what_they_want(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "STOP_S", 0.3)
    async with relay(tmp_path) as running:
        host, port = running.url.removeprefix("ws://").split(":")
        _, writer = await asyncio.open_connection(host, int(port))
        writer.write(b"GET / HTTP/1.1\r\n")
        await asyncio.sleep(0.1)
        began = time.monotonic()
    assert time.monotonic() - began < 3
    writer.close()


async def test_it_stops_even_if_somebody_does_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program, "STOP_S", 0.3)
    async with asyncio.timeout(10), relay(tmp_path) as running:
        sleeper = await dial(f"{running.url}/v1/link/{new_id()}")
        await until(lambda: running.server._lines)
        [line] = running.server._lines.values()
        fill_the_network(line)
        await asyncio.sleep(0.1)
        assert line._unread > 1_000_000 and not line.socket.why_gone
        began = time.monotonic()
    assert time.monotonic() - began < 3
    sleeper.transport.abort()


class FewFiles(Program):
    """A relay that may have 64 files and connections open. launchd gives a program 256."""

    limit = "-S"
    """``-S``: a limit that the relay may raise by itself. ``-H``: one that it may not."""

    def command(self) -> list[str]:
        raised = f'ulimit -S -n 64 && ulimit {self.limit} -n 64 && exec "$@"'
        return ["/bin/sh", "-c", raised, "sh", *super().command()]


@contextlib.asynccontextmanager
async def beside_many_who_say_nothing(relay: Program) -> AsyncIterator[None]:
    await relay.start()
    silent: list[socket.socket] = []
    try:
        for _ in range(100):
            with contextlib.suppress(OSError):
                silent.append(socket.create_connection(("127.0.0.1", relay.port), 5))
        await asyncio.sleep(1)
        yield
    finally:
        for one in silent:
            one.close()
        relay.end(signal.SIGTERM)


async def test_many_who_say_nothing_lock_nobody_out(tmp_path: Path) -> None:
    relay = FewFiles(tmp_path)
    async with beside_many_who_say_nothing(relay), dial(f"{relay.url}/v1/link/{new_id()}") as mac:
        assert (await hear(mac, "prove"))["v"] == 1


async def test_whatever_goes_wrong_the_log_stays_short_and_in_one_form(tmp_path: Path) -> None:
    """The library that opens connections has words of its own for having no room, very many."""

    relay = FewFiles(tmp_path)
    relay.limit = "-H"
    async with beside_many_who_say_nothing(relay):
        pass
    events = [json.loads(line)["event"] for line in relay.log.read_text().splitlines()]
    assert events[0] == "started" and "trouble" in events and events[-1] == "stopped"
    assert len(events) < 10


STARTS_A_RELAY = """
import asyncio, pathlib, sys, time
from cortex.tests.link.driver import Program

relay = Program(pathlib.Path(sys.argv[1]))
asyncio.run(relay.start())
print(relay.port, relay._process.pid, flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
async def test_no_relay_outlives_the_tests_that_started_it(tmp_path: Path, how: signal.Signals) -> None:
    """Not even if they are ended from outside, by a time limit for example."""

    tests = subprocess.Popen(
        [sys.executable, "-c", STARTS_A_RELAY, str(tmp_path)], cwd=ROOT, stdout=subprocess.PIPE, text=True
    )
    assert tests.stdout is not None
    port, group = map(int, (await asyncio.to_thread(tests.stdout.readline)).split())
    try:
        assert (await ask(f"ws://127.0.0.1:{port}/"))[0] == 200
        tests.send_signal(how)
        tests.wait(5)

        def gone() -> bool:
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1):
                return False
            return True

        await until(gone, within=5)
    finally:
        tests.stdout.close()
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group, signal.SIGKILL)


# -- the examples in relay/ --------------------------------------------------


def _unit() -> list[str]:
    unit = configparser.RawConfigParser(strict=False)
    unit.optionxform = str  # type: ignore[assignment,method-assign]
    unit.read(ROOT / "relay" / "cortex-relay.service", encoding="utf-8")
    command = unit["Service"]["ExecStart"].replace("${CREDENTIALS_DIRECTORY}/", "")
    return shlex.split(command.replace("${STATE_DIRECTORY}", "data"))


def _property_list() -> list[str]:
    said = plistlib.loads((ROOT / "relay" / "cortex-relay.plist").read_bytes())
    shell, option, line = said["ProgramArguments"]
    assert (shell, option) == ("/bin/sh", "-c")
    return shlex.split(line.partition(" exec ")[2].partition(" 2>>")[0])


def _container() -> list[str]:
    text = (ROOT / "relay" / "Containerfile").read_text(encoding="utf-8")
    [command] = re.findall(r"^ENTRYPOINT (.+)$", text, re.MULTILINE)
    [variables] = re.findall(r"^ENV (.+)$", text, re.MULTILINE)
    options = dict(item.split("=") for item in variables.split() if item.startswith("CORTEX_RELAY_"))
    assert options == {"CORTEX_RELAY_DATA": "/data"}
    copied = re.findall(r"^COPY (.+) \S+$", text, re.MULTILINE)
    assert all((ROOT / path).exists() for line in copied for path in line.split())
    return [*json.loads(command), "--data", "data"]


@pytest.mark.parametrize("example", [_unit, _property_list, _container])
def test_the_examples_start_this_program_with_options_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: Callable[[], list[str]]
) -> None:
    python, *rest = example()
    assert python.rpartition("/")[2] == "python" and rest[:2] == ["-m", "cortex.link.server"]
    monkeypatch.chdir(tmp_path)
    Path("door-key").write_text(DOOR_KEY)
    if example is _container:  # its variables are in the guide
        monkeypatch.setenv("CORTEX_RELAY_DOOR_KEY_FILE", "door-key")
        monkeypatch.setenv("CORTEX_RELAY_NAME", "relay.example.com")
    settings = program.read_settings(rest[2:])
    assert settings.data == Path("data") and settings.host == "127.0.0.1"
    # Without a name it would play along with a false relay.
    assert settings.name == "relay.example.com"


def test_a_relay_of_ones_own_gets_what_cortex_was_tested_with_and_nothing_else() -> None:
    lock = tomllib.loads((ROOT / "cortex" / "uv.lock").read_text(encoding="utf-8"))
    locked = {package["name"]: package for package in lock["package"]}
    said = (ROOT / "relay" / "requirements.txt").read_text(encoding="utf-8").replace("\\\n", "")
    pinned = [line.split() for line in said.splitlines() if not line.startswith("#")]
    assert [one[0].partition("==")[0] for one in pinned] == ["cffi", "cryptography", "pycparser", "websockets"]
    for named, *prints in pinned:
        name, _, version = named.partition("==")
        files = [locked[name]["sdist"], *locked[name]["wheels"]]
        assert version == locked[name]["version"]
        assert {*prints} == {f"--hash={file['hash']}" for file in files}, name
    container = (ROOT / "relay" / "Containerfile").read_text(encoding="utf-8")
    [base] = re.findall(r"^FROM (.+)$", container, re.MULTILINE)
    assert re.fullmatch(r"\S+@sha256:[0-9a-f]{64}", base), "another one could go by the same name"


# -- real Macs, and a relay that dies ----------------------------------------

RELAYS = [
    Program,
    pytest.param(
        Worker,
        marks=pytest.mark.skipif(
            os.environ.get("CORTEX_RELAY_WRANGLER") != "1", reason="only when asked, needs npm ci"
        ),
    ),
]


@pytest.fixture(params=RELAYS)
async def alone(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Program]:
    """A relay in a process of its own."""

    running: Program = request.param(tmp_path)
    await running.start()
    try:
        yield running
    finally:
        running.end(signal.SIGKILL)


Scene = Callable[[Mac, Mac], Awaitable[None]]


async def with_two_macs(relay: Program, scene: Scene) -> None:
    book = Mac.founder(relay.url)
    async with book.running():
        await until(lambda: book.node.connection == "up")
        studio = await introduce(book)
        async with studio.running():
            await agree(book, studio)
            await scene(book, studio)
            await agree(book, studio)
    assert not [news for mac in (book, studio) for news in mac.news if isinstance(news, Trouble)]


async def test_two_macs_link_talk_and_take_turns(alone: Program) -> None:
    async def scene(book: Mac, studio: Mac) -> None:
        for number in range(5):
            await book.write(f"book {number}")
            await studio.write(f"studio {number}")
        await agree(book, studio)
        assert len(book.node.state.goals) == 10
        # The person was at the book a while ago, and now sits down at the studio.
        await book.touch(idle_ms=50_000)
        await until(book.may_speak)
        await studio.touch()
        await until(studio.may_speak)
        assert not book.may_speak()

    await with_two_macs(alone, scene)


async def test_what_was_written_out_of_touch_arrives_later(alone: Program) -> None:
    async def scene(book: Mac, studio: Mac) -> None:
        for _ in range(3):
            studio.online = False
            studio.lose_connection()
            await until(lambda: studio.node.connection == "down")
            for number in range(10):
                await book.write(f"book {time.monotonic_ns()} {number}")
                await studio.write(f"studio {time.monotonic_ns()} {number}")
            studio.online = True
            await agree(book, studio)
        assert len(studio.node.state.goals) >= 50

    await with_two_macs(alone, scene)


async def test_a_relay_that_is_killed_forgets_nothing_it_confirmed(alone: Program) -> None:
    async def scene(book: Mac, studio: Mac) -> None:
        for turn in range(3):
            start = book.confirmed
            for number in range(40):
                await book.write(f"{turn} book {number}")
                await studio.write(f"{turn} studio {number}")
            # In the middle of the stream, with letters on the way in both directions.
            await until(lambda start=start: book.confirmed > start + 5)
            await asyncio.to_thread(alone.end, signal.SIGKILL)
            confirmed = {mac.identity.mac: mac.confirmed for mac in (book, studio)}
            for mac in (book, studio):
                mac.heard.clear()
            await alone.start()
            await agree(book, studio)
            tips = book.last("welcome")["tips"]
            for name, seq in confirmed.items():
                assert tips[name][0] >= seq, "the relay lost what it had confirmed"

    await with_two_macs(alone, scene)


async def test_a_relay_restored_from_a_copy_catches_up_from_the_macs(tmp_path: Path) -> None:
    running = Program(tmp_path)
    await running.start()
    data, copy = tmp_path / "data", tmp_path / "copy"

    async def scene(book: Mac, studio: Mac) -> None:
        with contextlib.closing(sqlite3.connect(data / "relay.sqlite3")) as db:
            db.execute("VACUUM INTO ?", (str(copy),))
        for number in range(20):
            await book.write(f"after the copy {number}")
        await studio.touch()
        await until(studio.may_speak)
        await agree(book, studio)
        token = studio.node.floor.token
        await asyncio.to_thread(running.end, signal.SIGTERM)
        shutil.rmtree(data)
        data.mkdir()
        shutil.copy(copy, data / "relay.sqlite3")
        await running.start()
        await agree(book, studio)
        # It learned the latest token, and nobody else was let speak meanwhile.
        assert studio.last("welcome")["floor"]["token"] >= token
        assert not book.may_speak()

    try:
        await with_two_macs(running, scene)
    finally:
        running.end(signal.SIGKILL)


def test_a_port_that_is_taken_is_said_in_plain_words(tmp_path: Path) -> None:
    relay = Program(tmp_path)
    with socket.create_server(("127.0.0.1", relay.port)):
        ended = subprocess.run(
            relay.command(), cwd=ROOT, env=relay.environment(), capture_output=True, text=True, timeout=30
        )
    assert ended.returncode == 1 and ended.stderr.startswith("the relay cannot run: ")
    assert ended.stderr.count("\n") == 1
