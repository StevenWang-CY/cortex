"""The way to the relay: what is said at its door, what a refusal means, and what goes over it."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import logging
import socket
import ssl
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from cortex.link import connection, wire
from cortex.link.connection import CLOCK_WAS_SET, CUT, Line, Patience, Unreached, dial, is_here
from cortex.tests.link.driver import free_port, until

SPACE = "/v1/link/" + "a" * 32
MEETING = "/v1/meet/" + "a" * 32 + "?as=guest"
DOOR = "a door key for this test"


@contextlib.asynccontextmanager
async def relay(
    talks: Callable[[ServerConnection], Awaitable[object]], **more: Any
) -> AsyncIterator[str]:
    """Something that listens on this Mac, and its address."""

    async with serve(talks, "127.0.0.1", 0, **more) as server:
        yield address(server)


def address(server: Server) -> str:
    return f"127.0.0.1:{server.sockets[0].getsockname()[1]}"


async def waits(line: ServerConnection) -> None:
    await line.wait_closed()


async def why(relay: str, way: str = SPACE, **more: Any) -> str:
    with pytest.raises(Unreached) as refused:
        await dial(relay, way, door=DOOR, **more)
    return refused.value.why


# -- the door --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "at_the_link", "at_a_meeting"),
    [
        (401, "door key", "door key"), (403, "no relay", "no relay"),
        (404, "no relay", "nobody there"), (409, "no relay", "taken"), (410, "no relay", "over"),
        (421, "no relay", "no relay"), (429, "no room", "no room"), (503, "no room", "no room"),
        (500, "no answer", "no answer"), (502, "no answer", "no answer"), (200, "no relay", "no relay"),
    ],
)  # fmt: skip
async def test_a_refusal_is_read_by_its_number(
    status: int, at_the_link: str, at_a_meeting: str
) -> None:
    def refuse(line: ServerConnection, request: Request) -> Response:
        return line.respond(HTTPStatus(status), "words that somebody may change at any time")

    async with relay(waits, process_request=refuse) as there:
        assert (await why(there), await why(there, MEETING)) == (at_the_link, at_a_meeting)


async def test_what_is_said_at_the_door_is_little_and_in_no_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    heard: list[Headers] = []

    def listen(line: ServerConnection, request: Request) -> None:
        heard.append(request.headers)

    async with relay(waits, process_request=listen) as there:
        await (await dial(there, SPACE, door=DOOR)).end()
        await (await dial(there, MEETING)).end()
    host, guest = heard
    assert host["Authorization"] == f"Bearer {DOOR}" and "Authorization" not in guest
    assert host["User-Agent"] == "Cortex-Link/1" and host["Host"] == there
    assert {name.lower() for name in guest} == {
        "host", "upgrade", "connection", "sec-websocket-key", "sec-websocket-version", "user-agent",
    }, "no origin, no cookie, nothing about this Mac"  # fmt: skip
    client = [record for record in caplog.records if "server" not in record.name]
    assert not any(DOOR in record.getMessage() for record in client)


async def test_nobody_is_sent_on_to_another_address() -> None:
    came: list[str] = []

    async def elsewhere(line: ServerConnection) -> None:
        came.append("here")

    async with relay(elsewhere) as other:

        def send_on(line: ServerConnection, request: Request) -> Response:
            return Response(302, "Found", Headers(Location=f"ws://{other}{request.path}"))

        async with relay(waits, process_request=send_on) as there:
            assert await why(there) == "no relay"
    assert came == []


async def test_nobody_answers() -> None:
    assert await why(f"127.0.0.1:{free_port()}") == "no answer"


async def test_a_relay_that_dies_in_the_middle_of_its_greeting() -> None:
    async def dies(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readline()
        writer.write(b"HTTP/1.1 101 Swit")
        writer.close()

    server = await asyncio.start_server(dies, "127.0.0.1", 0)
    async with server:
        assert await why(f"127.0.0.1:{server.sockets[0].getsockname()[1]}") == "no answer"


# -- a sealed way ------------------------------------------------------------------------


@pytest.fixture
def certificate(tmp_path: Path) -> Path:
    """One that only this test believes."""

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "relay.test")])
    now = datetime.datetime.now(datetime.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("relay.test")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    path = tmp_path / "relay.pem"
    path.write_bytes(
        made.public_bytes(serialization.Encoding.PEM)
        + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )  # fmt: skip
    return path


@pytest.fixture
def named(monkeypatch: pytest.MonkeyPatch) -> None:
    """``relay.test`` is this Mac, as far as somebody asks for its address."""

    real = socket.getaddrinfo
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, *more, **named: real("127.0.0.1" if host == "relay.test" else host, *more, **named),
    )  # fmt: skip


async def test_a_relay_has_to_prove_who_it_is(
    certificate: Path, named: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """To macOS, and to nobody else. Whoever sets a variable here does not speak for it."""

    monkeypatch.setenv("SSL_CERT_FILE", str(certificate))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(certificate)
    judge = ssl.create_default_context(cafile=str(certificate))
    async with relay(waits, ssl=server) as there:
        there = there.replace("127.0.0.1", "relay.test")
        assert await why(there) == "not trusted", "macOS knows nobody who vouches for it"
        await (await dial(there, SPACE, door=DOOR, tls=judge)).end()


async def test_nothing_goes_out_unsealed(named: None) -> None:
    """The same relay, but nobody has sealed the way. Not even the greeting is said."""

    heard = bytearray()

    async def listens(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError):
            heard.extend(await reader.read(4_096))
        writer.close()

    server = await asyncio.start_server(listens, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        assert await why(f"relay.test:{port}") in ("no answer", "no relay")
    assert heard[:1] == b"\x16", "it begins with TLS"
    assert DOOR.encode() not in heard and b"HTTP" not in heard


@pytest.mark.parametrize(
    ("relay", "here"),
    [
        ("127.0.0.1:9500", True), ("127.0.0.2", True), ("localhost", True), ("localhost:9500", True),
        ("[::1]:9500", True), ("[::1]", True), ("relay.example.org", False), ("10.0.0.7:9500", False),
        ("localhost.example.org", False), ("127.0.0.1.example.org", False), ("[2001:db8::1]:9500", False),
    ],
)  # fmt: skip
def test_only_this_very_mac_may_be_spoken_to_openly(relay: str, here: bool) -> None:
    assert is_here(relay) is here


@pytest.mark.parametrize(
    ("known", "way_out"),
    [
        ({}, None),
        ({"https": "http://proxy.example.org:8080"}, "http://proxy.example.org:8080"),
        ({"https": "http://web:1", "socks": "socks5://other:2"}, "http://web:1"),
        ({"all": "http://every:3"}, "http://every:3"),
        ({"http": "http://plain:4"}, None),
    ],
)
def test_the_proxy_of_the_mac_is_used(
    monkeypatch: pytest.MonkeyPatch, known: dict[str, str], way_out: str | None
) -> None:
    monkeypatch.setattr(connection, "getproxies", lambda: known)
    monkeypatch.setattr(connection, "proxy_bypass", lambda host: False)
    assert connection._go_out_by("relay.example.org") == way_out
    monkeypatch.setattr(connection, "proxy_bypass", lambda host: True)
    assert connection._go_out_by("relay.example.org") is None


async def test_a_proxy_that_nobody_here_can_use_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connection, "getproxies", lambda: {"socks": "socks5://proxy:1080"})
    monkeypatch.setattr(connection, "proxy_bypass", lambda host: False)
    assert await why("relay.example.org") == "proxy"


async def test_without_a_network_it_is_not_the_relay_that_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def nowhere(*_: Any, **__: Any) -> Any:
        raise socket.gaierror(8, "nodename nor servname provided, or not known")

    monkeypatch.setattr(socket, "getaddrinfo", nowhere)
    monkeypatch.setattr(connection, "way_out", lambda: "192.0.2.7")
    assert await why("relay.example.org") == "no answer"
    monkeypatch.setattr(connection, "way_out", lambda: "")
    assert await why("relay.example.org") == "no network"


# -- letters ------------------------------------------------------------------------------


async def test_letters_go_out_in_the_order_in_which_they_were_said() -> None:
    heard: list[Any] = []

    async def listens(line: ServerConnection) -> None:
        async for text in line:
            heard.append(wire.unpack(str(text))["n"])

    async with relay(listens) as there:
        line = await dial(there, SPACE, door=DOOR)
        for number in range(200):
            line.say({"op": "say", "n": number})
        await line.drained()
        line.say_goodbye()
        assert await line.hear() is None
        await line.end()
        await until(lambda: len(heard) == 200)
    assert heard == [*range(200)]


async def test_a_whole_season_fits_into_one_letter_and_nothing_larger() -> None:
    async def talks(line: ServerConnection) -> None:
        for size in (wire.MAX_FRAME_CHARS - 100, wire.MAX_FRAME_CHARS + 100):
            await line.send(wire.pack({"op": "entries", "much": "x" * size}))
        await line.wait_closed()

    async with relay(talks) as there:
        line = await dial(there, SPACE, door=DOOR)
        letter = await line.hear()
        assert letter is not None and len(letter["much"]) == wire.MAX_FRAME_CHARS - 100
        assert await line.hear() is None
        await line.end()


async def test_a_relay_that_is_busy_for_a_minute_is_not_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its answer to "are you there" waits behind everything else that is on its way. An hour of that
    takes a quarter of a minute here."""

    faster = 240.0
    for name in ("ASKS_EVERY", "ANSWERS_WITHIN"):
        monkeypatch.setattr(connection, name, getattr(connection, name) / faster)
    begun, done = threading.Event(), threading.Event()
    there: list[str] = []

    async def busy() -> None:
        async def talks(line: ServerConnection) -> None:
            for number in range(3):
                time.sleep(60 / faster)  # Nobody here does anything meanwhile, not even answer.
                await line.send(wire.pack({"op": "say", "n": number}))
                await asyncio.sleep(0.01)
            await line.wait_closed()

        async with serve(talks, "127.0.0.1", 0) as server:
            there.append(address(server))
            begun.set()
            while not done.is_set():
                await asyncio.sleep(0.01)

    thread = threading.Thread(target=lambda: asyncio.run(busy()))
    thread.start()
    try:
        await asyncio.to_thread(begun.wait, 10)
        line = await dial(there[0], SPACE, door=DOOR)
        assert [await line.hear() for _ in range(3)] == [{"op": "say", "n": n} for n in range(3)]
        await line.end()
    finally:
        done.set()
        await asyncio.to_thread(thread.join, 10)


@pytest.mark.parametrize("number", [1000, 1001, 1008, CLOCK_WAS_SET, 1013])
async def test_a_goodbye_has_a_number(number: int) -> None:
    async def leaves(line: ServerConnection) -> None:
        await line.send(wire.pack({"op": "prove"}))
        await line.close(number, "words")

    async with relay(leaves) as there:
        line = await dial(there, SPACE, door=DOOR)
        assert await line.hear() == {"op": "prove"}
        assert await line.hear() is None and line.goodbye == number
        await line.end()


async def test_whoever_is_cut_off_hears_of_it() -> None:
    async def cuts(line: ServerConnection) -> None:
        line.transport.abort()

    async with relay(cuts) as there:
        line = await dial(there, SPACE, door=DOOR)
        assert await line.hear() is None and line.goodbye == CUT
        line.say({"op": "say"})
        await line.drained()
        line.cut()
        await line.end()


@pytest.mark.parametrize("letter", [b"\x00\x01", "[]", '{"b": 1}', "not json", '{"a":1.5}'])
async def test_what_is_no_letter_is_said_to_be_none(letter: str | bytes) -> None:
    async def talks(line: ServerConnection) -> None:
        await line.send(letter)
        await line.wait_closed()

    async with relay(talks) as there:
        line = await dial(there, SPACE, door=DOOR)
        with pytest.raises(wire.Malformed):
            await line.hear()
        await line.end()


async def test_a_mistake_of_the_library_ends_the_connection_and_nothing_else() -> None:
    """If the relay hangs up while something is being sent, it stumbles over its own feet."""

    async with relay(waits) as there:
        line = await dial(there, SPACE, door=DOOR)

        async def stumbles(text: str) -> None:
            raise AttributeError("'NoneType' object has no attribute 'call_soon'")

        line._connection.send = stumbles  # type: ignore[method-assign, assignment]
        line.say({"op": "say"})
        assert await line.hear() is None
        await line.drained()
        await line.end()


async def test_a_transport_that_has_closed_by_itself_can_be_ended_again() -> None:
    """asyncio forgets the loop of one that still had something to write when it was closed, and
    then stumbles over whoever cuts it off."""

    async with relay(waits) as there:
        line = await dial(there, SPACE, door=DOOR)
        transport = line._connection.transport
        while not transport.get_write_buffer_size():
            transport.write(b"x" * 1_000_000)
        transport.close()
        transport._buffer.clear()  # type: ignore[attr-defined]
        transport._loop._remove_writer(transport._sock_fd)  # type: ignore[attr-defined]
        transport._call_connection_lost(None)  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            transport.abort()
        line.cut()
        await line.end()


async def test_an_end_that_is_ended_itself_leaves_no_connection_behind() -> None:
    """Somebody may leave a link while their Cortex is being ended. A connection that nobody holds any
    more goes on answering the relay, and the Mac would be there for all others."""

    there_now: set[ServerConnection] = set()

    async def stays(line: ServerConnection) -> None:
        there_now.add(line)
        await line.wait_closed()
        there_now.discard(line)

    async with relay(stays) as there:
        for turns in range(1, 8):
            line = await dial(there, SPACE, door=DOOR)
            ending = asyncio.create_task(line.end())
            for _ in range(turns):
                await asyncio.sleep(0)
            ending.cancel()
            await asyncio.gather(ending, return_exceptions=True)
        await until(lambda: not there_now, within=3)


async def speaks_into_the_void(line: Line) -> None:
    """Until nothing more goes out, because nobody reads at the other end."""

    for number in range(400):
        line.say({"op": "say", "n": number, "much": "x" * 100_000})
    await until(lambda: line._connection.paused)
    # What is going out at this moment waits for that.
    await asyncio.sleep(0.05)
    assert line._connection.paused


async def test_somebody_who_does_not_read_holds_nobody_up() -> None:
    async with relay(waits, max_queue=1, close_timeout=0.1) as there:
        line = await dial(there, SPACE, door=DOOR)
        await speaks_into_the_void(line)
        began = asyncio.get_running_loop().time()
        await asyncio.wait_for(line.end(), 5)
        assert asyncio.get_running_loop().time() - began < 3


async def test_a_relay_that_has_stopped_reading_is_not_there(monkeypatch: pytest.MonkeyPatch) -> None:
    """The library asks whether somebody is there, and that question would never go out either."""

    monkeypatch.setattr("cortex.link.connection.ANSWERS_WITHIN", 0.3)
    async with relay(waits, max_queue=1, close_timeout=0.1) as there:
        line = await dial(there, SPACE, door=DOOR)
        await speaks_into_the_void(line)
        assert await asyncio.wait_for(line.hear(), 5) is None and line.goodbye == CUT
        await asyncio.wait_for(line.drained(), 5)
        await line.end()


def test_the_longest_wait_doubles_and_every_wait_is_left_to_chance() -> None:
    patience = Patience()
    most = [2, 4, 8, 16, 32, 60, 60]
    waits = [patience.next() for _ in most]
    assert all(1 <= wait <= limit for wait, limit in zip(waits, most, strict=True))
    assert len(set(waits)) == len(waits)
    patience.restore()
    assert patience.next() <= 2
