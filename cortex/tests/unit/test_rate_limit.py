"""Whoever asks too often is told to wait, and for how long. Nobody else has to."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Route

from cortex.libs.auth import load_or_create_token
from cortex.libs.logging.structured import EventType
from cortex.services.api_gateway import context_routes, link_routes, routes
from cortex.services.api_gateway.app import create_app
from cortex.services.api_gateway.middleware.rate_limit import (
    DEFAULT_LIMITS,
    RateLimitMiddleware,
)
from cortex.tests.support.daemon import played

CONFIRM = "/privacy/context/confirm"


class Time:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


Asks = Callable[..., int]


@pytest.fixture
def time() -> Time:
    return Time()


@pytest.fixture
def client(time: Time) -> TestClient:
    """An application that answers whatever is asked, behind the limits alone."""

    app = FastAPI()
    limits = {"/shutdown": 2, CONFIRM: 1}
    app.add_middleware(RateLimitMiddleware, limits=limits, now=time)

    @app.post("/{path:path}")
    async def anything(path: str) -> str:
        return path

    return TestClient(app)


@pytest.fixture
def asks(client: TestClient) -> Asks:
    key = load_or_create_token()

    def ask(path: str, **headers: str) -> int:
        shown = headers or {"X-Cortex-Auth-Token": key}
        return client.post(path, headers=shown).status_code

    return ask


def test_there_is_room_again_when_the_first_request_is_a_minute_old(
    client: TestClient, asks: Asks, time: Time
) -> None:
    assert asks("/shutdown") == 200
    time.now += 10
    assert asks("/shutdown") == 200
    time.now += 10
    refused = client.post("/shutdown", headers={"X-Cortex-Auth-Token": load_or_create_token()})
    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "40")
    assert (refused.json()["error"], refused.json()["retry_after_seconds"]) == ("rate_limited", 40)
    time.now += 39.9
    assert asks("/shutdown") == 429
    time.now += 0.1
    assert asks("/shutdown") == 200, "and to be refused counts for nothing"
    assert asks("/shutdown") == 429


@pytest.mark.parametrize(
    ("first", "then", "answer"),
    [
        (CONFIRM, CONFIRM, 429),
        (CONFIRM, "/shutdown", 200),
        (CONFIRM, f"{CONFIRM}ed", 200),
        ("/health", "/health", 200),
    ],
)
def test_what_is_counted_together(asks: Asks, first: str, then: str, answer: int) -> None:
    assert asks(first) == 200
    assert asks(then) == answer


def test_nothing_below_a_whole_route_is_taken_for_it(asks: Asks) -> None:
    for _ in range(3):
        assert asks("/shutdown/extra") == 200
    assert asks("/shutdown") == 200


def test_nobody_without_the_key_uses_up_what_the_others_may_ask(asks: Asks) -> None:
    for _ in range(5):
        assert asks(CONFIRM, Accept="*/*") == 200
        assert asks(CONFIRM, **{"X-Cortex-Auth-Token": "0" * 64}) == 200
    either_way = {"Authorization": f"Bearer {load_or_create_token()}"}
    assert asks(CONFIRM, **either_way) == 200
    assert asks(CONFIRM, **either_way) == 429


def test_in_the_real_application_a_refusal_can_be_found_in_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setitem(DEFAULT_LIMITS, "/dashboard/raise", 1)
    client = TestClient(create_app(played(tmp_path).reach()))
    for _ in range(3):
        assert client.post("/dashboard/raise", json={}).status_code == 401
    key = {"X-Cortex-Auth-Token": load_or_create_token()}
    assert client.post("/dashboard/raise", json={}, headers=key).status_code == 200
    with caplog.at_level(logging.WARNING):
        refused = client.post(
            "/dashboard/raise", json={}, headers={**key, "X-Cortex-Request-ID": "cid_testabc01"}
        )
    assert (refused.status_code, refused.json()["correlation_id"]) == (429, "cid_testabc01")
    [line] = [r.getMessage() for r in caplog.records if EventType.RATE_LIMITED.value in r.getMessage()]
    assert "cid=cid_testabc01" in line
    assert "route=/dashboard/raise" in line


def test_what_costs_something_is_limited_and_every_limit_is_for_a_route_that_exists() -> None:
    # What goes to the relay is limited too. test_link_routes.py says that none of it is missing.
    others = {path: most for path, most in DEFAULT_LIMITS.items() if not path.startswith("/link/")}
    assert others == {CONFIRM: 30, "/shutdown": 5}
    there = [*routes.router.routes, *context_routes.router.routes, *link_routes.router.routes]
    assert set(DEFAULT_LIMITS) <= {route.path for route in there if isinstance(route, Route)}
