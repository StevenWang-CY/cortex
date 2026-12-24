"""Both sides know the key of this Mac, and neither says it. Whoever does not know it gets nowhere, on
either side of the door, and neither does somebody in between who hands on every word."""

from __future__ import annotations

import asyncio
import json
import socket as sockets
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
import websockets

from cortex.application.clock import FakeClock
from cortex.libs.auth import calling, load_or_create_token, rotate_token
from cortex.libs.auth.greeting import OVER_HTTP, Call, Greeting, address, new_nonce
from cortex.libs.schemas.protocol import CURRENT_PROTOCOL_VERSION
from cortex.libs.schemas.ws_message import GoalSet
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.api_gateway.letters import Anything, Letter
from cortex.services.api_gateway.line import Line
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.tests.support.daemon import played
from cortex.tests.support.greeting import KnowsTheKey, agreed, asks, greets
from cortex.tests.support.socket import Peer, until

A_GREETING = Greeting("3.0", "a" * 64, "b" * 64, "127.0.0.1:9473", 86_400_000)
KEY = "k" * 64


# -- a proof ----------------------------------------------------------------


@pytest.mark.parametrize(
    "other",
    [
        replace(A_GREETING, version="2.0"),
        replace(A_GREETING, version=OVER_HTTP),
        replace(A_GREETING, client_nonce="b" * 64),
        replace(A_GREETING, cortex_nonce="a" * 64),
        replace(A_GREETING, client_nonce="b" * 64, cortex_nonce="a" * 64),
        replace(A_GREETING, at="127.0.0.1:9472"),
        replace(A_GREETING, at="[::1]:9473"),
        replace(A_GREETING, listening_ms=86_400_001),
    ],
    ids=lambda other: other.text("client").replace("\n", " ")[:60],
)
def test_a_proof_is_good_for_one_greeting_and_nothing_else(other: Greeting) -> None:
    for side in ("cortex", "client"):
        proof = A_GREETING.proof(KEY, side)
        assert A_GREETING.is_proven(KEY, side, proof)
        assert not other.is_proven(KEY, side, proof)


def test_neither_side_can_use_the_proof_of_the_other_and_nobody_one_made_with_another_key() -> None:
    ours, theirs = A_GREETING.proof(KEY, "client"), A_GREETING.proof(KEY, "cortex")
    assert not A_GREETING.is_proven(KEY, "cortex", ours)
    assert not A_GREETING.is_proven(KEY, "client", theirs)
    assert not A_GREETING.is_proven(KEY[1:], "client", ours)
    for nonsense in ("", ours[:-1], f"{ours} ", ours.upper(), "ü" * 64):
        assert not A_GREETING.is_proven(KEY, "client", nonsense)


def test_no_number_comes_twice() -> None:
    assert len({new_nonce() for _ in range(1_000)}) == 1_000


# -- at the door ------------------------------------------------------------


class Gate:
    """A server that has left a key, and what gets through to it."""

    def __init__(self) -> None:
        self.key = load_or_create_token()
        self.server = WebSocketServer()
        self.heard: list[str] = []
        self.server.bind({
            MessageType.GOAL_SET: Letter(GoalSet, self._goal),
            MessageType.SHUTDOWN: Letter(Anything, self._quit),
        })  # fmt: skip

    async def _goal(self, line: Line, goal: GoalSet) -> None:
        self.heard.append(goal.title)

    async def _quit(self, line: Line, said: Anything) -> None:
        self.heard.append("quit")

    async def hears_from(self, peer: Peer) -> Greeting:
        """Somebody knocks. What both know once Cortex has answered."""

        nonce = new_nonce()
        peer.open()
        peer.say("AUTH", **asks(nonce))
        return agreed(nonce, await peer.hears("AUTH_PROOF"), peer.socket.local_address)

    async def has_sent_away(self, peer: Peer, code: int, why: str) -> None:
        """Whatever they say after that, nobody hears it."""

        peer.say("IDENTIFY", client_type="chrome", client_instance_id="a_browser")
        peer.say("GOAL_SET", title="Mine")
        peer.say("SHUTDOWN")
        await until(lambda: peer.socket.closed)
        assert peer.socket.closed == (code, why)
        assert (self.server.connected(), self.heard) == ([], [])
        assert "AUTH_OK" not in {frame["type"] for frame in peer.heard}


@pytest.fixture
async def gate() -> AsyncIterator[Gate]:
    gate = Gate()
    yield gate
    await gate.server.stop()


async def test_cortex_proves_itself_first_and_says_nothing_else_before_the_client_has(
    gate: Gate,
) -> None:
    peer = Peer(gate.server)
    greeting = await gate.hears_from(peer)
    [said] = peer.heard
    assert said["type"] == "AUTH_PROOF"
    assert greeting.is_proven(gate.key, "cortex", said["payload"]["proof"])
    assert gate.key not in json.dumps(peer.heard)
    peer.say("AUTH_PROOF", proof=greeting.proof(gate.key, "client"))
    await peer.hears("AUTH_OK")
    assert [frame["type"] for frame in peer.heard] == ["AUTH_PROOF", "AUTH_OK"]


Proof = Callable[[Greeting, Peer], Awaitable[object]]


async def _nothing(greeting: Greeting, peer: Peer) -> object:
    return None


async def _of_cortex_itself(greeting: Greeting, peer: Peer) -> object:
    return peer.told("AUTH_PROOF")[0]["proof"]


async def _with_another_key(greeting: Greeting, peer: Peer) -> object:
    return greeting.proof("0" * 64, "client")


async def _of_another_version(greeting: Greeting, peer: Peer) -> object:
    return replace(greeting, version="2.0").proof(load_or_create_token(), "client")


async def _the_key(greeting: Greeting, peer: Peer) -> object:
    return load_or_create_token()


@pytest.mark.parametrize(
    "shows",
    [_nothing, _of_cortex_itself, _with_another_key, _of_another_version, _the_key],
    ids=lambda shows: shows.__name__.strip("_").replace("_", " "),
)
async def test_nobody_comes_in_with_another_proof_than_the_right_one(
    gate: Gate, shows: Proof
) -> None:
    peer = Peer(gate.server)
    greeting = await gate.hears_from(peer)
    peer.say("AUTH_PROOF", proof=await shows(greeting, peer))
    await gate.has_sent_away(peer, 1011, "invalid proof")


async def test_nobody_comes_in_with_the_proof_of_another_connection(gate: Gate) -> None:
    """Not even while that one is still open, and with the number that was sent there."""

    first, second, nonce = Peer(gate.server), Peer(gate.server), new_nonce()
    for peer in (first, second):
        peer.open()
        peer.say("AUTH", **asks(nonce))
    there = agreed(nonce, await first.hears("AUTH_PROOF"), first.socket.local_address)
    await second.hears("AUTH_PROOF")
    second.say("AUTH_PROOF", proof=there.proof(gate.key, "client"))
    await gate.has_sent_away(second, 1011, "invalid proof")
    first.say("AUTH_PROOF", proof=there.proof(gate.key, "client"))
    await first.hears("AUTH_OK")


async def test_a_key_that_was_replaced_during_the_greeting_opens_nothing_any_more(
    gate: Gate,
) -> None:
    peer = Peer(gate.server)
    greeting = await gate.hears_from(peer)
    new = rotate_token()
    peer.say("AUTH_PROOF", proof=greeting.proof(gate.key, "client"))
    await gate.has_sent_away(peer, 1011, "invalid proof")
    back = Peer(gate.server)
    greeting = await gate.hears_from(back)
    assert greeting.is_proven(new, "cortex", back.told("AUTH_PROOF")[0]["proof"])
    back.say("AUTH_PROOF", proof=greeting.proof(new, "client"))
    await back.hears("AUTH_OK")


async def test_without_a_key_of_its_own_cortex_proves_nothing_and_lets_nobody_in(
    gate: Gate, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cortex.services.api_gateway.door.load_token_or_none", lambda: None)
    peer = Peer(gate.server)
    peer.open()
    peer.say("AUTH", **asks(new_nonce()))
    await gate.has_sent_away(peer, 1011, "there is no key")
    assert peer.heard == []


@pytest.mark.parametrize("said", ["AUTH", "IDENTIFY", "GOAL_SET", "SHUTDOWN", "AUTH_OK"])
async def test_nothing_but_the_proof_is_heard_once_cortex_has_proven_itself(
    gate: Gate, said: str
) -> None:
    peer = Peer(gate.server)
    await gate.hears_from(peer)
    peer.say(said, title="Mine", auth_token=load_or_create_token(), **asks(new_nonce()))
    await gate.has_sent_away(peer, 1011, "auth required")
    assert len(peer.told("AUTH_PROOF")) == 1


@pytest.mark.parametrize("before", ["", "a number", "a number, and the proof of Cortex"])
async def test_nobody_ends_cortex_who_is_not_in(gate: Gate, before: str) -> None:
    """Not even somebody who knows the key and says it, as extensions up to version 0.6 did."""

    peer = Peer(gate.server)
    if "proof" in before:
        await gate.hears_from(peer)
    else:
        peer.open()
        if before:
            peer.say("AUTH", **asks(new_nonce()))
    peer.say("SHUTDOWN", auth_token=gate.key)
    await gate.has_sent_away(peer, 1011, "auth required")


async def test_whoever_is_in_may_end_cortex_before_they_have_said_who_they_are(gate: Gate) -> None:
    peer = Peer(gate.server)
    greeting = await gate.hears_from(peer)
    peer.say("AUTH_PROOF", proof=greeting.proof(gate.key, "client"))
    peer.say("SHUTDOWN")
    await until(lambda: gate.heard == ["quit"])


@pytest.mark.parametrize("word", ["", "AUTH", "AUTH and nonsense, again and again"])
async def test_the_time_for_the_greeting_is_for_all_of_it(
    gate: Gate, monkeypatch: pytest.MonkeyPatch, word: str
) -> None:
    """Wherever it was broken off, and whatever else is said meanwhile that nobody understands."""

    monkeypatch.setattr("cortex.services.api_gateway.websocket_server.DEADLINE", 0.2)
    peer = Peer(gate.server)
    if word:
        await gate.hears_from(peer)
    else:
        peer.open()
    async with asyncio.timeout(20):
        while not peer.socket.closed:
            if "again" in word:
                peer.socket.put("{ what is that")
            await asyncio.sleep(0.01)
    assert peer.socket.closed == (1008, "auth timeout")


async def test_an_extension_from_before_is_told_that_it_is_out_of_date(
    gate: Gate, caplog: pytest.LogCaptureFixture
) -> None:
    """It shows its key at once. Nobody looks at that, and nobody writes it down."""

    offers = {"protocol_version": "2.0", "supported_protocol_versions": ["2.0"]}
    for old in (offers, {"protocol_version": "1.0"}, {}):
        peer = Peer(gate.server)
        peer.open()
        peer.say("AUTH", auth_token=gate.key, **old)
        await gate.has_sent_away(peer, 1002, "unsupported protocol")
        [error] = peer.told("PROTOCOL_ERROR")
        assert error["code"] == "unsupported_protocol"
        assert error["supported_protocol_versions"] == [CURRENT_PROTOCOL_VERSION]
    assert gate.key not in caplog.text


# -- somebody else in the place of Cortex -----------------------------------


class Between:
    """Takes the place of Cortex and hands every word on to the real one, and back."""

    def __init__(self, port: int = 0) -> None:
        self._door = sockets.create_server(("127.0.0.1", port))
        self._door.setblocking(False)
        self.port = int(self._door.getsockname()[1])
        self.heard = b""
        """What it has got out of the client."""
        self._works: list[asyncio.Task[None]] = []

    async def takes(self) -> sockets.socket:
        """Somebody has called, and it has picked up."""

        caller, _ = await asyncio.get_running_loop().sock_accept(self._door)
        return caller

    def gives_the_port_back(self) -> None:
        """Whoever has called before is still on the line."""

        self._door.close()

    async def hands_on(self, caller: sockets.socket, port: int) -> None:
        there = sockets.socket()
        there.setblocking(False)
        await asyncio.get_running_loop().sock_connect(there, ("127.0.0.1", port))
        self._works += [
            asyncio.create_task(self._pass(caller, there, listens=True)),
            asyncio.create_task(self._pass(there, caller)),
        ]

    async def _pass(self, one: sockets.socket, other: sockets.socket, listens: bool = False) -> None:
        loop = asyncio.get_running_loop()
        with suppress(OSError):
            while said := await loop.sock_recv(one, 65_536):
                self.heard += said if listens else b""
                await loop.sock_sendall(other, said)
        with suppress(OSError):
            other.shutdown(sockets.SHUT_WR)

    async def goes(self) -> None:
        self._door.close()
        for work in self._works:
            work.cancel()
        await asyncio.gather(*self._works, return_exceptions=True)


@asynccontextmanager
async def _cortex(port: int = 0) -> AsyncIterator[tuple[WebSocketServer, int]]:
    load_or_create_token()
    server, door = WebSocketServer(), sockets.create_server(("127.0.0.1", port))
    await server.start(door)
    try:
        yield server, int(door.getsockname()[1])
    finally:
        await server.stop()


def _dials(port: int) -> asyncio.Task[websockets.ClientConnection]:
    """Somebody calls, and waits until whoever has picked up lets them speak."""

    async def dial() -> websockets.ClientConnection:
        return await websockets.connect(f"ws://127.0.0.1:{port}", proxy=None)

    return asyncio.create_task(dial())


async def _answer_to(call: Call, line: websockets.ClientConnection) -> tuple[Greeting, str]:
    """What the client takes the greeting for, and the proof that it gets."""

    await line.send(json.dumps({"type": "AUTH", "payload": asks(call.nonce)}))
    said = json.loads(await line.recv())["payload"]
    return agreed(call.nonce, said, line.remote_address), said["proof"]


async def test_whoever_has_reached_cortex_knows_it() -> None:
    async with _cortex() as (_, port):
        await asyncio.sleep(0.05)
        call = Call()
        line = await _dials(port)
        assert call.has_reached_cortex(load_or_create_token(), *await _answer_to(call, line))
        await line.close()


async def test_handing_every_word_on_to_a_cortex_at_another_port_is_of_no_use() -> None:
    """Somebody has moved it, or runs a second one from its source, and the client does not know."""

    between, key = Between(), load_or_create_token()
    async with _cortex() as (_, port):
        await asyncio.sleep(0.05)
        call = Call()
        dialling = _dials(between.port)
        await between.hands_on(await between.takes(), port)
        greeting, proof = await _answer_to(call, line := await dialling)
        real = replace(greeting, at=address("127.0.0.1", port))
        assert call.has_reached_cortex(key, real, proof), "it is a proof of the real one"
        assert not call.has_reached_cortex(key, greeting, proof)
        await line.close()
    await between.goes()
    assert key.encode() not in between.heard


async def test_giving_the_port_back_and_keeping_the_line_is_of_no_use() -> None:
    """The one way to be in between at the very address of Cortex: pick up while it does not run,
    keep the caller waiting, and let it have the port when it begins."""

    between, key = Between(), load_or_create_token()
    call = Call()
    dialling = _dials(between.port)
    caller = await between.takes()
    between.gives_the_port_back()
    async with _cortex(between.port) as (_, port):
        await between.hands_on(caller, port)
        greeting, proof = await _answer_to(call, line := await dialling)
        assert greeting.is_proven(key, "cortex", proof), "it is a proof of the real one, for this place"
        assert not call.has_reached_cortex(key, greeting, proof), "it did not listen here by then"
        await line.close()
        await asyncio.sleep(0.05)
        later = Call()
        line = await _dials(port)
        assert later.has_reached_cortex(key, *await _answer_to(later, line))
        await line.close()
    await between.goes()


def test_with_the_lid_closed_cortex_does_not_get_any_older(monkeypatch: pytest.MonkeyPatch) -> None:
    """The clock of whoever has called may stand still then. If that of Cortex went on, it would soon
    have listened for longer than a call that somebody else has picked up before it was there."""

    clock = FakeClock()
    monkeypatch.setattr("cortex.services.api_gateway.websocket_server.SYSTEM_CLOCK", clock)
    server = WebSocketServer()
    clock.advance(monotonic_ns=2_000_000_000)
    clock.sleep(3_600_000)
    assert server.listening_ms() == 2_000


async def test_whoever_calls_while_cortex_still_begins_has_reached_cortex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ports are the first thing it has. Whoever calls then waits until the rest is there."""

    daemon, called = played(tmp_path), asyncio.Event()
    take_up = daemon.take_up

    async def slowly() -> None:
        await called.wait()
        await asyncio.sleep(0.1)
        await take_up()

    monkeypatch.setattr(daemon, "take_up", slowly)
    life = asyncio.create_task(daemon.run())
    await until(DaemonProcess.written)
    await asyncio.sleep(0.02)
    call = Call()
    dialling = _dials(daemon.config.api.ws_port)
    called.set()
    line = await dialling
    assert call.has_reached_cortex(load_or_create_token(), *await _answer_to(call, line))
    await line.close()
    await daemon.stop()
    await life


async def test_the_whole_greeting_over_a_real_socket() -> None:
    async with _cortex() as (server, port):
        async with websockets.connect(f"ws://127.0.0.1:{port}", proxy=None) as line:
            await greets(line)
            who = {"client_type": "vscode", "client_instance_id": "vscode_window"}
            await line.send(json.dumps({"type": "IDENTIFY", "payload": who}))
            await until(server.connected)


# -- the same over HTTP, before the key is shown ----------------------------


class Listener(ThreadingHTTPServer):
    """Somebody at a port, and what they were asked and shown."""

    def __init__(self, handler: type[KnowsTheKey]) -> None:
        asked: list[tuple[str, str | None]] = []

        def do_POST(self: KnowsTheKey) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            asked.append((self.path, self.headers.get("X-Cortex-Auth-Token")))
            self.says(200, b"done")

        super().__init__(("127.0.0.1", 0), type("Handler", (handler,), {"do_POST": do_POST}))
        self.asked, self.port = asked, self.server_port
        Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    def handle_error(self, request: object, client_address: object) -> None:
        """Whoever has asked hangs up in the middle of it, and that is what is tried here."""

    def asks_it(self) -> tuple[int, bytes]:
        return calling.ask("127.0.0.1", self.port, "POST", "/shutdown", key=KEY, within=5)

    def goes(self) -> None:
        self.shutdown()
        self.server_close()


Listens = Callable[[type[KnowsTheKey]], Listener]


@pytest.fixture
def listens() -> Iterator[Listens]:
    there: list[Listener] = []

    def listen(handler: type[KnowsTheKey]) -> Listener:
        there.append(Listener(handler))
        return there[-1]

    yield listen
    for one in there:
        one.goes()


class Knows(KnowsTheKey):
    key = KEY


def test_the_key_goes_to_whoever_knows_it(listens: Listens) -> None:
    there = listens(Knows)
    assert there.asks_it() == (200, b"done")
    assert there.asked == [("/shutdown", KEY)]
    assert calling.is_cortex("127.0.0.1", there.port, KEY, within=5)


def _that_says(code: int, what: bytes) -> type[KnowsTheKey]:
    class Says(KnowsTheKey):
        def do_GET(self) -> None:
            self.says(code, what)

    return Says


class AnotherKey(KnowsTheKey):
    key = "0" * 64


class HasOnlyJustBegun(Knows):
    """It has the key, but it was somebody else who could have picked up."""

    listening_ms = 0


class LeadsElsewhere(KnowsTheKey):
    def do_GET(self) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", f"http://127.0.0.1:1{self.path}")
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.mark.parametrize(
    "somebody",
    [
        AnotherKey, HasOnlyJustBegun, LeadsElsewhere,
        _that_says(200, b""), _that_says(200, b"{"), _that_says(200, b"null"), _that_says(200, b"[" * 4_000),
        _that_says(200, b'{"nonce": "a", "listening_ms": "9", "proof": "b"}'),
        _that_says(200, b'{"nonce": "a", "listening_ms": 1e99, "proof": 7}'),
        _that_says(200, b'{"nonce": "a", "listening_ms": 99999999999, "proof": "b"}'),
        _that_says(404, b'{"detail": "Not Found"}'), _that_says(200, b" " * 100_000),
    ],
)  # fmt: skip
def test_nobody_else_gets_to_see_it_or_what_was_to_be_asked(
    listens: Listens, somebody: type[KnowsTheKey]
) -> None:
    there = listens(somebody)
    with pytest.raises(calling.NotCortex):
        there.asks_it()
    assert there.asked == []
    assert not calling.is_cortex("127.0.0.1", there.port, KEY, within=5)


class HangsUp(Knows):
    def do_GET(self) -> None:
        super().do_GET()
        self.close_connection = True
        self.connection.shutdown(sockets.SHUT_RDWR)


class SaysGoodbye(Knows):
    """It wants another connection for each question, and says so."""

    protocol_version = "HTTP/1.0"


@pytest.mark.parametrize("ends", [HangsUp, SaysGoodbye])
def test_a_line_that_ends_after_the_proof_is_not_opened_again(
    listens: Listens, ends: type[KnowsTheKey]
) -> None:
    """Cortex may have ended, and somebody else pick up the next time."""

    there = listens(ends)
    with pytest.raises(ConnectionError):
        there.asks_it()
    assert there.asked == []


def test_a_proof_is_good_only_for_the_place_where_it_was_asked_for(
    listens: Listens,
) -> None:
    """Somebody asks the real one, which listens elsewhere, and passes its answer on."""

    real = listens(Knows)

    class PassesOn(KnowsTheKey):
        def do_GET(self) -> None:
            self.says(*calling.ask("127.0.0.1", real.port, "GET", self.path, within=5))

    there = listens(PassesOn)
    with pytest.raises(calling.NotCortex):
        there.asks_it()
    assert (there.asked, real.asked) == ([], [])
