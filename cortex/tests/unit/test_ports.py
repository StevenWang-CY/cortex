"""The ports of this Mac on which Cortex listens are named in one place."""

from __future__ import annotations

from cortex.libs.config import ports
from cortex.libs.config.settings import APIConfig


def test_the_daemon_listens_where_everybody_looks_for_it() -> None:
    """The extensions have these two numbers built in."""

    assert (ports.HTTP_API_PORT, ports.WEBSOCKET_PORT) == (9472, 9473)
    assert (APIConfig().port, APIConfig().ws_port) == (9472, 9473)
