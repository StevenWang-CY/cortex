"""Who gets in, what they may say, and that a slow one holds up nobody else."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic import BaseModel

from cortex.application.clock import SYSTEM_CLOCK
from cortex.libs.auth import load_or_create_token
from cortex.libs.auth.greeting import new_nonce
from cortex.libs.schemas.protocol import CURRENT_PROTOCOL_VERSION
from cortex.libs.schemas.ws_message import GoalSet, WSMessage
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway import line as line_module
from cortex.services.api_gateway.door import is_ours
from cortex.services.api_gateway.letters import Anything, Letter
from cortex.services.api_gateway.line import Line
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.tests.support.greeting import agreed, asks, greets
from cortex.tests.support.socket import Peer, settled, until


class Answer(BaseModel):
    text: str


class World:
    """A server that has left a key, and somebody who writes down what gets through to them."""

    def __init__(self) -> None:
        self.key = load_or_create_token()
        self.server = WebSocketServer()
        self.goals: list[tuple[str, str]] = []
        self.synced: list[dict[str, Any]] = []
        self.came: list[str] = []
        self.went: list[str] = []
        self.server.bind(
            {
                MessageType.GOAL_SET: Letter(GoalSet, self._goal),
                MessageType.ACTIVITY_SYNC: Letter(Anything, self._sync, ("chrome", "edge")),
                MessageType.REQUEST_CLAUDE: Letter(
                    Anything, self._claude, ("desktop",), MessageType.CLAUDE_VIEW
                ),
                MessageType.REQUEST_WENT: Letter(
                    Anything, self._fails, ("desktop",), MessageType.WENT_VIEW
                ),
            },
            arrived=self._arrives,
            gone=lambda line: self.went.append(line.id),
        )

    async def _arrives(self, line: Line) -> None:
        self.came.append(line.id)
        line.say("DAY_VIEW", {"rev": len(self.came)})

    async def _goal(self, line: Line, goal: GoalSet) -> None:
        self.goals.append((line.kind, goal.title))

    async def _sync(self, line: Line, said: Anything) -> None:
        self.synced.append(said.said)

    async def _claude(self, line: Line, said: Anything) -> Answer:
        return Answer(text="nothing")

    async def _fails(self, line: Line, said: Anything) -> Answer:
        raise RuntimeError("nobody expected this")

    async def comes(self, kind: str = "desktop", name: str = "") -> Peer:
        return await Peer(self.server, kind, name).comes()


@pytest.fixture
async def world() -> AsyncIterator[World]:
    world = World()
    yield world
    await world.server.stop()


# -- getting in -------------------------------------------------------------


async def test_whoever_knows_the_key_and_says_who_they_are_is_told_how_things_stand(
    world: World,
) -> None:
    peer = await world.comes("chrome")
    await peer.hears("DAY_VIEW")
    assert [frame["type"] for frame in peer.heard] == ["AUTH_PROOF", "AUTH_OK", "DAY_VIEW"]
    assert {frame["protocol_version"] for frame in peer.heard} == {CURRENT_PROTOCOL_VERSION}
    [line] = world.server.connected()
    assert (line.kind, line.id) == ("chrome", peer.name)


async def test_nothing_is_heard_before_the_greeting(world: World) -> None:
    peer = Peer(world.server)
    peer.open()
    peer.say("GOAL_SET", title="Mine")
    peer.say("AUTH", **asks(new_nonce()))
    await until(lambda: peer.socket.closed)
    assert (peer.socket.closed, world.goals, peer.heard) == ((1011, "auth required"), [], [])


async def test_whoever_says_nothing_is_not_waited_for(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cortex.services.api_gateway.websocket_server.DEADLINE", 0.01)
    peer = Peer(world.server)
    peer.open()
    await until(lambda: peer.socket.closed)
    assert peer.socket.closed == (1008, "auth timeout")


@pytest.mark.parametrize(
    ("offer", "code"),
    [
        ({"supported_protocol_versions": ["9.0"]}, "unsupported_protocol"),
        ({"supported_protocol_versions": ["two"]}, "malformed_protocol"),
        ({"supported_protocol_versions": "3.0"}, "malformed_protocol"),
        ({"nonce": None}, "malformed_protocol"),
        ({"nonce": "A" * 64}, "malformed_protocol"),
        ({"nonce": "a" * 63}, "malformed_protocol"),
    ],
)
async def test_without_a_common_language_the_client_is_told_so(
    world: World, offer: dict[str, object], code: str
) -> None:
    peer = Peer(world.server)
    peer.open()
    peer.say("AUTH", **{**asks(new_nonce()), **offer})
    await until(lambda: peer.socket.closed)
    assert peer.socket.closed is not None and peer.socket.closed[0] == 1002
    assert peer.told("PROTOCOL_ERROR")[0]["code"] == code


async def test_whoever_does_not_say_who_they_are_is_not_heard(world: World) -> None:
    peer, nonce = Peer(world.server), new_nonce()
    peer.open()
    peer.say("AUTH", **asks(nonce))
    greeting = agreed(nonce, await peer.hears("AUTH_PROOF"), peer.socket.local_address)
    peer.say("AUTH_PROOF", proof=greeting.proof(world.key, "client"))
    for wrong in ({"client_type": "safari", "client_instance_id": "x" * 9}, {"client_type": "chrome"}):
        peer.say("IDENTIFY", **wrong)
    peer.say("GOAL_SET", title="Mine")
    await peer.hears("AUTH_OK")
    await settled()
    assert (world.server.connected(), world.goals, world.came) == ([], [], [])


@pytest.mark.parametrize(
    ("origin", "ours"),
    [
        (None, True), ("chrome-extension://abc", True), ("vscode-webview://abc", True),
        ("", False), ("null", False), ("https://example.com", False),
        ("http://localhost:3000", False), ("https://chrome-extension://abc", False),
    ],
)  # fmt: skip
def test_a_web_page_is_turned_away_by_where_it_comes_from(origin: str | None, ours: bool) -> None:
    assert is_ours(origin) is ours


async def test_the_same_over_a_real_socket() -> None:
    import socket as sockets

    import websockets

    server, door = WebSocketServer(), sockets.create_server(("127.0.0.1", 0))
    assert not server.is_running
    await server.start(door)
    assert server.is_running
    address = f"ws://127.0.0.1:{door.getsockname()[1]}"
    try:
        with pytest.raises(websockets.exceptions.InvalidStatus) as refused:
            async with websockets.connect(address, additional_headers={"Origin": "https://a.org"}):
                pass
        assert refused.value.response.status_code == 403
        async with websockets.connect(address) as socket:
            await greets(socket)
            who = {"client_type": "vscode", "client_instance_id": "vscode_window"}
            await socket.send(json.dumps({"type": "IDENTIFY", "payload": who}))
            await until(server.connected)
            server.say("GOAL_SET", {"title": "x"}, "vscode")
            assert json.loads(await socket.recv())["payload"] == {"title": "x"}
            asyncio.get_running_loop().call_soon(lambda: asyncio.ensure_future(server.stop()))
            with pytest.raises(websockets.exceptions.ConnectionClosedOK):
                await socket.recv()
    finally:
        await server.stop()
    assert not server.is_running


# -- coming and going -------------------------------------------------------


async def test_every_window_is_greeted_also_the_second_of_its_kind(world: World) -> None:
    first, second = await world.comes("vscode"), await world.comes("vscode")
    assert world.came == [first.name, second.name]
    await first.goes()
    assert (world.went, [line.id for line in world.server.connected()]) == ([first.name], [second.name])


async def test_a_client_that_comes_back_takes_the_place_of_its_old_connection(world: World) -> None:
    old = await world.comes("chrome", "browser_profile")
    new = await world.comes("chrome", "browser_profile")
    assert old.socket.closed == (1000, "superseded by stable-instance reconnect")
    assert len(world.server.connected()) == 1
    world.server.say("DAY_VIEW", {"rev": 7})
    await until(lambda: {"rev": 7} in new.told("DAY_VIEW"))
    assert {"rev": 7} not in old.told("DAY_VIEW")


async def test_the_latest_comes_first_and_kinds_can_be_told_apart(world: World) -> None:
    for kind in ("desktop", "chrome", "vscode", "edge"):
        await world.comes(kind)
    assert [line.kind for line in world.server.connected()] == ["edge", "vscode", "chrome", "desktop"]
    assert [line.kind for line in world.server.connected("chrome", "edge")] == ["edge", "chrome"]


# -- what is said -----------------------------------------------------------


async def test_each_message_reaches_whoever_takes_it(world: World) -> None:
    peer = await world.comes("vscode")
    peer.say("GOAL_SET", title="Thesis")
    await until(lambda: world.goals)
    assert world.goals == [("vscode", "Thesis")]


async def test_what_makes_no_sense_ends_nothing(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    peer = await world.comes("chrome")
    for raw in ("", "{", "[]", '{"type": "NOBODY_KNOWS"}', '{"type": "GOAL_SET", "payload": {"title": ["secret"]}}'):
        peer.socket.put(raw)
    peer.say("STATE_UPDATE")
    peer.say("GOAL_SET", title="Thesis")
    await until(lambda: world.goals)
    assert world.goals == [("chrome", "Thesis")]
    assert "secret" not in caplog.text


async def test_half_a_sign_in_a_title_costs_nobody_the_rest(world: World) -> None:
    """Browsers cut titles, also in the middle of a smiley, and tell of many pages at once."""

    peer = await world.comes("chrome")
    titles = [f"Party {chr(0xD83D)}", "日本語 😀", "a \\ud83d in a text"]
    peer.say("ACTIVITY_SYNC", activities=titles)
    await until(lambda: world.synced)
    assert world.synced == [{"activities": ["Party ?", *titles[1:]]}]


async def test_nobody_can_say_what_is_not_theirs_to_say(world: World) -> None:
    editor, browser = await world.comes("vscode"), await world.comes("edge")
    editor.say("ACTIVITY_SYNC", activities=[1])
    browser.say("ACTIVITY_SYNC", activities=[2])
    browser.say("REQUEST_CLAUDE", "question")
    await until(lambda: world.synced)
    await settled()
    assert (world.synced, browser.told("CLAUDE_VIEW")) == ([{"activities": [2]}], [])


async def test_a_message_that_comes_twice_counts_once(world: World) -> None:
    peer = await world.comes()
    frame = {"type": "GOAL_SET", "payload": {"title": "x"}, "event_id": "0" * 8 + "-0000-4000-8000-" + "0" * 12}
    for _ in range(3):
        peer.socket.put(json.dumps(frame))
    peer.say("GOAL_SET", title="y")
    await until(lambda: ("desktop", "y") in world.goals)
    assert world.goals == [("desktop", "x"), ("desktop", "y")]


async def test_what_was_said_right_before_the_end_still_counts(world: World) -> None:
    peer = await world.comes()
    peer.say("GOAL_SET", title="Thesis")
    await peer.goes()
    await until(lambda: world.goals)


async def test_what_was_said_right_before_the_end_counts_also_if_cortex_was_saying_something(world: World) -> None:
    """Cortex finds out first that nobody listens any more, and only then reads what they had said."""

    peer = await world.comes()
    [line] = world.server.connected()
    line.say("DAY_VIEW", {"rev": 9})
    peer.say("GOAL_SET", title="Thesis")
    await peer.goes()
    await settled()
    assert not line.open and world.goals == [("desktop", "Thesis")] and world.went == [peer.name]


# -- questions --------------------------------------------------------------


async def test_a_question_gets_its_answer_by_its_name(world: World) -> None:
    peer = await world.comes()
    peer.say("REQUEST_CLAUDE", "question_1")
    await peer.hears("CLAUDE_VIEW")
    [frame] = [frame for frame in peer.heard if frame["type"] == "CLAUDE_VIEW"]
    assert (frame["payload"], frame["correlation_id"]) == ({"text": "nothing"}, "question_1")


async def test_a_question_that_cannot_be_answered_is_not_left_open(world: World) -> None:
    peer = await world.comes()
    peer.say("REQUEST_WENT", "question_1")
    assert (await peer.hears("ERROR"))["code"] == "no_answer"
    assert peer.heard[-1]["correlation_id"] == "question_1"


async def test_cortex_asks_and_gets_an_answer(world: World) -> None:
    peer = await world.comes("chrome")
    peer.answers("CONTEXT_REQUEST", browser_context={"tabs": 3})
    [line] = world.server.connected()
    assert await line.ask("CONTEXT_REQUEST", within=1) == {"browser_context": {"tabs": 3}}


async def test_a_question_may_be_asked_while_a_message_of_the_same_client_is_taken(
    world: World,
) -> None:
    """A press may need to know what the very window has open in which it was pressed."""

    peer = await world.comes("vscode")
    peer.answers("WORKSPACE_REPORT", repositories=["a"])
    found: list[object] = []

    async def press(line: Line, said: Anything) -> None:
        found.append(await line.ask("WORKSPACE_REPORT", within=1))

    world.server.bind({MessageType.SUGGESTION_ACT: Letter(Anything, press)})
    peer.say("SUGGESTION_ACT")
    await until(lambda: found)
    assert found == [{"repositories": ["a"]}]


async def test_whoever_does_not_answer_or_leaves_has_nothing_to_say(world: World) -> None:
    peer = await world.comes("chrome")
    [line] = world.server.connected()
    assert await line.ask("CONTEXT_REQUEST", within=0.01) == {}
    waiting = asyncio.create_task(line.ask("CONTEXT_REQUEST", within=60))
    await settled()
    await peer.goes()
    async with asyncio.timeout(1):
        assert await waiting == {}
    assert await line.ask("CONTEXT_REQUEST", within=60) == {}


async def test_nobody_can_answer_for_somebody_else(world: World) -> None:
    asked, other = await world.comes("chrome"), await world.comes("edge")
    line = world.server.connected("chrome")[0]
    waiting = asyncio.create_task(line.ask("CONTEXT_REQUEST", within=1))
    await asked.hears("CONTEXT_REQUEST")
    name = asked.heard[-1]["correlation_id"]
    other.say("CONTEXT_RESPONSE", name, browser_context="wrong")
    await settled()
    asked.say("CONTEXT_RESPONSE", name, browser_context="right")
    assert await waiting == {"browser_context": "right"}


# -- slow ones --------------------------------------------------------------


async def test_a_client_that_does_not_read_holds_up_nobody_else(world: World) -> None:
    slow, quick = await world.comes("chrome"), await world.comes("edge")
    slow.socket.reads.clear()
    for number in range(50):
        world.server.say("GOAL_SET", {"title": str(number)})
    await quick.hears("GOAL_SET", 50)
    assert [payload["title"] for payload in quick.told("GOAL_SET")] == [str(n) for n in range(50)]
    assert slow.told("GOAL_SET") == []


async def test_of_a_document_only_the_latest_counts_and_everything_else_arrives(
    world: World,
) -> None:
    peer = await world.comes()
    await peer.hears("DAY_VIEW")
    peer.socket.reads.clear()
    for rev in range(100, 150):
        world.server.say("DAY_VIEW", {"rev": rev})
        world.server.say("GOAL_SET", {"title": str(rev)})
        await asyncio.sleep(0)
    peer.socket.reads.set()
    await until(lambda: {"rev": 149} in peer.told("DAY_VIEW"))
    assert len(peer.told("DAY_VIEW")) <= 3
    await peer.hears("GOAL_SET", 50)


async def test_a_client_that_has_stopped_reading_is_cut_off(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(line_module, "PATIENCE", 0.01)
    peer = await world.comes()
    peer.socket.reads.clear()
    world.server.say("GOAL_SET", {"title": "x"})
    await until(lambda: peer.socket.closed)
    assert peer.socket.closed == (1011, "slow consumer")
    await until(lambda: not world.server.connected())


@pytest.mark.parametrize("why", ["it has stopped reading", "it has come back on another"])
async def test_whoever_was_cut_off_is_not_heard_any_more(
    world: World, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """The goodbye takes its time. What a client says meanwhile it says again on its next line."""

    monkeypatch.setattr(line_module, "PATIENCE", 0.01)
    peer = await world.comes("chrome", "browser_profile")

    async def takes_its_time(code: int = 1000, reason: str = "") -> None:
        peer.socket.closed = code, reason

    monkeypatch.setattr(peer.socket, "close", takes_its_time)
    if why == "it has stopped reading":
        peer.socket.reads.clear()
        world.server.say("GOAL_SET", {"title": "x"})
    else:
        await world.comes("chrome", "browser_profile")
    await until(lambda: peer.socket.closed)
    peer.say("GOAL_SET", title="too late")
    await settled()
    assert world.goals == []
    monkeypatch.undo()
    await peer.goes()


async def test_whoever_has_stopped_reading_is_gone_for_everybody(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over a real socket. No goodbye goes out to them any more, and the library would wait for that
    for ever."""

    import socket as sockets

    import websockets

    monkeypatch.setattr(line_module, "PATIENCE", 0.2)
    door = sockets.create_server(("127.0.0.1", 0))
    await world.server.start(door)
    async with websockets.connect(f"ws://127.0.0.1:{door.getsockname()[1]}") as hangs:
        await greets(hangs)
        who = {"client_type": "chrome", "client_instance_id": "browser_profile"}
        await hangs.send(json.dumps({"type": "IDENTIFY", "payload": who}))
        await until(world.server.connected)
        hangs.transport.pause_reading()
        for _ in range(300):
            world.server.say("GOAL_SET", {"title": "x" * 100_000}, "chrome")
        await until(lambda: world.went == ["browser_profile"], within=8)
        assert not world.server.connected()
        hangs.transport.abort()


async def test_nobody_piles_up_messages_for_ever(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(line_module, "MOST", 10)
    peer = await world.comes()
    peer.socket.reads.clear()
    for number in range(20):
        world.server.say("GOAL_SET", {"title": str(number)})
    await until(lambda: peer.socket.closed)


async def test_the_last_words_are_said_before_the_end(world: World) -> None:
    peer = await world.comes()
    world.server.say("GOAL_SET", {"title": "goodbye"})
    await world.server.stop()
    assert peer.told("GOAL_SET") == [{"title": "goodbye"}]
    assert peer.socket.closed == (1000, "Cortex has ended")


# -- the desktop in the same process ----------------------------------------


async def test_the_desktop_in_this_process_is_a_client_like_any_other(world: World) -> None:
    heard: list[tuple[str, dict[str, Any], str | None]] = []
    window = await world.server.join("window_one", lambda *said: heard.append(said))
    assert [line.kind for line in world.server.connected()] == ["desktop"]
    await window.say("GOAL_SET", {"title": "Thesis"})
    assert world.goals == [("desktop", "Thesis")]
    await window.say("REQUEST_CLAUDE", {}, answers="question_1")
    await until(lambda: len(heard) == 2)
    assert [name for name, _, _ in heard] == ["DAY_VIEW", "CLAUDE_VIEW"]
    assert heard[-1][1:] == ({"text": "nothing"}, "question_1")
    window.leave()
    assert (world.server.connected(), world.went) == ([], ["window_one"])


async def test_what_the_desktop_does_with_a_message_stops_nobody(world: World) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("the window is gone")

    await world.server.join("window_one", broken)
    peer = await world.comes("chrome")
    await until(lambda: [line.kind for line in world.server.connected()] == ["chrome"])
    world.server.say("GOAL_SET", {"title": "x"})
    await peer.hears("GOAL_SET")


# -- the envelope -----------------------------------------------------------


def test_a_message_says_when_it_was_said_on_both_clocks() -> None:
    message = WSMessage.from_clock(clock=SYSTEM_CLOCK, type="GOAL_SET", payload={"title": "x"})
    again = WSMessage.from_json(message.to_json())
    assert again == message
    assert again.boot_id == SYSTEM_CLOCK.boot_id
