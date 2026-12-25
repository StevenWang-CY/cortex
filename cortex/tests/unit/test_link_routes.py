"""Linking over HTTP: who may ask, how often, what comes back, and what never gets into a log."""

from __future__ import annotations

import asyncio
import logging
import signal
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest

from cortex.libs.auth import load_or_create_token
from cortex.services.api_gateway.app import create_app
from cortex.services.api_gateway.link_routes import router
from cortex.services.api_gateway.middleware.rate_limit import DEFAULT_LIMITS
from cortex.tests.link.driver import DOOR_KEY, until
from cortex.tests.support.linked import Patient, WholeMac


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


class Desk:
    """The desktop app of one Mac, as far as it asks over HTTP."""

    def __init__(self, mac: WholeMac) -> None:
        self.mac = mac
        self._http = httpx.AsyncClient(
            transport=httpx.ASGITransport(create_app(mac.mac.daemon.reach())),
            base_url="http://127.0.0.1", headers={"X-Cortex-Auth-Token": load_or_create_token()},
        )  # fmt: skip

    async def asks(self, path: str, **body: object) -> httpx.Response:
        return await self._http.post(path, json=body)

    async def does(self, path: str, **body: object) -> None:
        answer = await self.asks(path, **body)
        assert (answer.status_code, answer.json()) == (200, {"ok": True}), answer.text


@pytest.fixture
async def studio(tmp_path: Path) -> AsyncIterator[Desk]:
    mac = await WholeMac(tmp_path, "Mac Studio").begins()
    yield Desk(mac)
    await mac.parts.macs.close()
    await mac.dies()


@pytest.fixture
async def book(tmp_path: Path) -> AsyncIterator[Desk]:
    mac = await WholeMac(tmp_path, "MacBook").begins()
    yield Desk(mac)
    await mac.parts.macs.close()
    await mac.dies()


def test_every_route_has_a_limit() -> None:
    paths = {route.path for route in router.routes}  # type: ignore[attr-defined]
    assert paths == {path for path in DEFAULT_LIMITS if path.startswith("/link/")}


async def test_nobody_asks_without_the_key_of_this_mac(studio: Desk) -> None:
    http = httpx.AsyncClient(
        transport=httpx.ASGITransport(create_app(studio.mac.mac.daemon.reach())),
        base_url="http://127.0.0.1",
    )
    for route in router.routes:
        answer = await http.post(route.path, json={})  # type: ignore[attr-defined]
        assert answer.status_code == 401


async def test_the_whole_way_and_not_a_word_of_it_in_the_log(
    studio: Desk, book: Desk, relay: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await studio.does("/link/code", relay=relay, door_key=DOOR_KEY)
    await until(lambda: studio.mac.macs["invitation"] is not None)
    code = studio.mac.macs["invitation"]["code"]
    await book.does("/link/join", relay=relay, code=code)
    await until(lambda: studio.mac.macs["arrival"] is not None)
    await studio.does("/link/answer", yes=True)
    await until(lambda: studio.mac.is_up and book.mac.is_up)

    await book.does("/link/name", label="The small one")
    await until(lambda: studio.mac.macs["macs"][1]["label"] == "The small one")
    await studio.does("/link/share", what="workspace", on=True)
    await studio.does("/link/apart", on=True)
    await until(lambda: studio.mac.macs["shares_workspace"] and studio.mac.macs["speaks_apart"])
    await studio.does("/link/door", door_key=DOOR_KEY)
    await studio.does("/link/retry")
    await studio.does("/link/code")
    await until(lambda: studio.mac.macs["invitation"] is not None)
    another = studio.mac.macs["invitation"]["code"]
    await studio.does("/link/code/hide")
    await studio.does("/link/join/stop")
    await studio.does("/link/unlink", mac=book.mac.link.mac)
    await until(lambda: not book.mac.link.belongs)
    await studio.does("/link/leave")

    # The one that was unlinked throws its keys away once it has forgotten the link.
    await until(lambda: not studio.mac.pocket.kept and not book.mac.pocket.kept)
    for secret in (DOOR_KEY, code, another, code.replace("-", "")):
        assert secret not in caplog.text


async def test_what_comes_to_nothing_says_why_in_a_sentence(studio: Desk, relay: str) -> None:
    refused = await studio.asks("/link/code", relay=relay, door_key="a key of some other relay")
    assert refused.status_code == 409
    assert refused.json() == {"detail": "The relay does not take this door key."}
    nobody = await studio.asks("/link/answer", yes=True)
    assert (nobody.status_code, nobody.json()["detail"]) == (409, "Nobody is at the door any more.")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/link/code", {"relay": "wss://relay.example.org/x", "door_key": DOOR_KEY}),
        ("/link/code", {"relay": "relay.example.org/../secret", "door_key": DOOR_KEY}),
        ("/link/code", {"relay": "RELAY.example.org", "door_key": DOOR_KEY}),
        ("/link/code", {"relay": "user@relay.example.org", "door_key": DOOR_KEY}),
        ("/link/code", {"relay": "relay.example.org", "door_key": "too short"}),
        ("/link/code", {"relay": "relay.example.org", "door_key": "two lines of text\nHost: x"}),
        ("/link/join", {"relay": "relay.example.org", "code": "short"}),
        ("/link/unlink", {"mac": "../../etc"}),
        ("/link/share", {"what": "pictures", "on": True}),
        ("/link/name", {"label": ""}),
        ("/link/leave", {"really": True}),
    ],
)
async def test_nonsense_is_turned_away_before_anybody_acts(
    studio: Desk, path: str, body: dict[str, object]
) -> None:
    answer = await studio.asks(path, **body)
    if path == "/link/leave":
        assert answer.status_code == 200, "it takes no body, so there is nothing to read in one"
        return
    assert answer.status_code == 422
    for said in body.values():
        assert str(said) not in answer.text or said in (True, "", "short"), "nothing is said back"


async def test_a_relay_may_have_a_port_and_an_address_of_numbers() -> None:
    from cortex.libs.schemas.link import UseCode

    for relay in ("relay.example.org", "relay.example.org:8443", "localhost:9500", "10.0.0.7", "[::1]:9500"):
        assert UseCode(relay=relay, code="ABCD-EFGH-JKMN-PQRS").relay == relay


def test_secrets_are_in_no_picture_of_a_request() -> None:
    from cortex.libs.schemas.link import GiveKey, ShowCode, UseCode

    for request in (
        ShowCode(relay="relay.example.org", door_key=DOOR_KEY), GiveKey(door_key=DOOR_KEY),
        UseCode(relay="relay.example.org", code="ABCD-EFGH-JKMN-PQRS"),
    ):  # fmt: skip
        assert DOOR_KEY not in repr(request) and "ABCD" not in repr(request)


async def test_whoever_presses_again_and_again_is_told_to_wait(studio: Desk) -> None:
    answers = [(await studio.asks("/link/leave")).status_code for _ in range(8)]
    assert answers == [200] * 6 + [429] * 2
