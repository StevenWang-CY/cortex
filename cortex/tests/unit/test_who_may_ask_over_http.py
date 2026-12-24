"""Without the key of this Mac nobody gets anything out of Cortex, or anything into it."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from cortex.libs.auth import load_or_create_token
from cortex.libs.logging.structured import EventType
from cortex.services.api_gateway import routes, study_routes
from cortex.services.api_gateway.app import create_app
from cortex.services.api_gateway.middleware.capability_gate import MAX_REQUEST_BODY_BYTES
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import played

WRONG = "0" * 64
JSON = {"content-type": "application/json"}


def _all(of: list[object]) -> list[tuple[str, str]]:
    return sorted(
        (method, re.sub(r"{\w+}", "x", route.path))
        for route in of
        if isinstance(route, APIRoute)
        for method in route.methods
    )


@pytest.fixture
def key() -> str:
    return load_or_create_token()


@pytest.fixture
def daemon(tmp_path: Path) -> CortexDaemon:
    return played(tmp_path)


@pytest.fixture
def client(daemon: CortexDaemon) -> TestClient:
    return TestClient(create_app(daemon.reach()))


ROUTES = _all([route for part in (routes, study_routes) for route in part.router.routes])


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_wants_the_key(client: TestClient, method: str, path: str) -> None:
    for shown in ({}, {"Authorization": f"Bearer {WRONG}"}, {"X-Cortex-Auth-Token": WRONG}):
        answer = client.request(method, path, headers=shown)
        assert (answer.status_code, answer.headers["WWW-Authenticate"]) == (401, "Bearer")


def test_anybody_may_ask_whether_cortex_is_there_and_whether_it_is_cortex(
    client: TestClient, key: str
) -> None:
    """Nobody can know that before, and until they do they show nobody the key."""

    assert _all(list(routes.health_router.routes)) == [("GET", "/health"), ("GET", "/key/proof")]
    for shown in ({}, {"Authorization": f"Bearer {WRONG}"}):
        assert client.get("/health", headers=shown).status_code == 200
        assert client.get("/key/proof", params={"nonce": "a" * 64}, headers=shown).status_code == 200
        assert key not in client.get("/key/proof", params={"nonce": "a" * 64}).text
    for nonsense in ({}, {"nonce": ""}, {"nonce": "a" * 65}, {"nonce": "a\nb" * 20}):
        assert client.get("/key/proof", params=nonsense).status_code == 422


def test_the_key_can_be_shown_in_either_way(client: TestClient, key: str) -> None:
    for shown in ({"Authorization": f"Bearer {key}"}, {"X-Cortex-Auth-Token": key}):
        assert client.post("/dashboard/raise", headers=shown, json={}).status_code == 200


def test_nothing_is_read_from_whoever_has_no_key(client: TestClient, key: str) -> None:
    """Something that cannot be parsed is answered with 422 once it has been read."""

    for shown, answer in ((JSON, 401), ({**JSON, "X-Cortex-Auth-Token": key}, 422)):
        nonsense = client.post("/dashboard/raise", content=b"{not json", headers=shown)
        assert nonsense.status_code == answer


def test_too_much_is_not_read_from_anybody(client: TestClient, key: str) -> None:
    shown = {**JSON, "X-Cortex-Auth-Token": key}
    fits = b'"' + b"a" * (MAX_REQUEST_BODY_BYTES - 2) + b'"'
    assert client.post("/dashboard/raise", content=fits, headers=shown).status_code == 422
    assert client.post("/dashboard/raise", content=fits + b" ", headers=shown).status_code == 413


def test_a_browser_may_ask_whether_it_may_ask(client: TestClient) -> None:
    asks = {"Origin": "http://localhost", "Access-Control-Request-Method": "POST"}
    assert client.options("/dashboard/raise", headers=asks).status_code == 200


def test_whoever_tries_the_door_is_in_the_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="cortex.services.api_gateway.auth"):
        client.post("/dashboard/raise")
        client.post("/dashboard/raise", headers={"X-Cortex-Auth-Token": WRONG})
    said = [r.getMessage() for r in caplog.records if EventType.AUTH_REJECTED.value in r.getMessage()]
    assert ["reason=missing path=/dashboard/raise" in said[0], "reason=invalid" in said[1]] == [
        True, True,
    ]  # fmt: skip


def test_the_documentation_is_there_only_for_whoever_switched_it_on(
    client: TestClient, daemon: CortexDaemon
) -> None:
    pages = ("/docs", "/redoc", "/openapi.json")
    assert [client.get(page).status_code for page in pages] == [401] * 3
    daemon.config.api.expose_api_docs = True
    developing = TestClient(create_app(daemon.reach()))
    assert [developing.get(page).status_code for page in pages] == [200] * 3
    assert developing.get("/storage/status").status_code == 401
