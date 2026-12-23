"""A desk at which somebody asks Claude, and a server that answers in the place of a provider."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from cortex.tests.support.claude import Desk, Reply, Server, Sit


@pytest.fixture(autouse=True)
def _no_key_of_whoever_runs_this(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_LOG",
        "ANTHROPIC_CUSTOM_HEADERS", "AWS_BEARER_TOKEN_BEDROCK", "AWS_REGION",
        "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "CLOUDSDK_CONFIG",
    ):  # fmt: skip
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
async def sit(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Sit]:
    """``await sit(reply, reply, provider="bedrock")``"""

    servers: list[Server] = []

    async def down(*replies: Reply, **config: Any) -> Desk:
        server = Server(*replies)
        await server.__aenter__()
        servers.append(server)
        return Desk(monkeypatch, server, **config)

    yield down
    for server in servers:
        await server.__aexit__()
