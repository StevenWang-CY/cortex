"""A desk at which somebody asks Claude, and a server that answers in the place of a provider."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from cortex.tests.support.claude import Desk, Reply, Server, Sit

KEYS = (
    "ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_CLOUD_PROJECT", "CLOUDSDK_CONFIG", "ANTHROPIC_LOG",
)  # fmt: skip
NOBODY = "http://127.0.0.1:9"
FOR_ANOTHER_PROGRAM = {
    "ANTHROPIC_AUTH_TOKEN": "sk-ant-oat01-of-another-program",
    "ANTHROPIC_BASE_URL": NOBODY, "ANTHROPIC_BEDROCK_BASE_URL": NOBODY,
    "ANTHROPIC_VERTEX_BASE_URL": NOBODY, "ANTHROPIC_VERTEX_PROJECT_ID": "another-project",
    "ANTHROPIC_PROFILE": "somebody", "AWS_REGION": "ap-south-1", "CLOUD_ML_REGION": "asia-east1",
    "ANTHROPIC_CUSTOM_HEADERS": "Authorization: Bearer of-a-gateway\nx-api-key: another-key\n"
    "x-team: a-secret-project\nanthropic-beta: context-1m-2025-08-07",
}  # fmt: skip


@pytest.fixture(autouse=True)
def _what_somebody_has_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """No key of whoever runs this. And in every test here there is much that somebody may have
    set for another program with the same SDK: Cortex goes by none of it, and passes none on."""

    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    for name, value in FOR_ANOTHER_PROGRAM.items():
        monkeypatch.setenv(name, value)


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
