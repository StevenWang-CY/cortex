"""The real daemon on ports of its own, and real connections to it.

Only the Mac under it is played: its camera, and what macOS knows of the moment.
"""

from __future__ import annotations

import asyncio
import socket as sockets
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

import websockets

from cortex.application.clock import SYSTEM_CLOCK, Clock, FakeClock
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.libs.ports.clients import Kind
from cortex.libs.ports.mac import Mac
from cortex.services.api_gateway.line import Line
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.claude import Planner
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.looking import Eyes
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import PlayedMac, the_computer
from cortex.tests.support.socket import Peer, Socket, until


def a_free_port() -> int:
    with sockets.socket() as there:
        there.bind(("127.0.0.1", 0))
        return int(there.getsockname()[1])


class Wire(WebSocketServer):
    """Stands where a client in a test expects the server, and is a real connection to it."""

    def __init__(self, daemon: CortexDaemon) -> None:
        super().__init__()
        self._there = daemon.server
        self._address = f"ws://127.0.0.1:{daemon.config.api.ws_port}"
        self._wires: dict[Socket, websockets.ClientConnection] = {}

    def connected(self, *kinds: Kind) -> Sequence[Line]:
        return self._there.connected(*kinds)

    async def breaks(self, client: Peer) -> None:
        """This program has crashed. Nobody says goodbye."""

        self._wires[client.socket].transport.abort()
        await until(lambda: client.socket.closed)

    async def _serve(self, socket: Socket) -> None:
        # Neither a browser nor the desktop asks whether Cortex is still there.
        async with websockets.connect(self._address, ping_interval=None) as wire:
            self._wires[socket], socket.local_address = wire, wire.remote_address

            async def say() -> None:
                async for raw in socket:
                    await wire.send(raw)
                await wire.close()

            saying = asyncio.create_task(say())
            try:
                async for raw in wire:
                    await socket.send(str(raw))
            except (ConnectionError, websockets.ConnectionClosedError):
                pass  # It went away while something was still on its way to it, or crashed.
            finally:
                await socket.close()
                await asyncio.gather(saying, return_exceptions=True)


def played(
    folder: Path, *, clock: Clock = SYSTEM_CLOCK, mac: Mac | None = None, eyes: Eyes | None = None,
    planner: Callable[..., Planner] = AnthropicPlanner,
) -> CortexDaemon:  # fmt: skip
    """A daemon that nobody has started yet. Unless a test says otherwise, nobody is at its Mac."""

    if mac is None:
        nobody = PlayedMac(FakeClock())
        nobody.locked = True
        mac = nobody
    seeing = eyes or PlayedEyes()
    daemon = CortexDaemon(
        CortexConfig(
            storage=StorageConfig(path=str(folder)),
            api=APIConfig(port=a_free_port(), ws_port=a_free_port()),
        ),
        clock=clock, mac=mac, camera=lambda *_: seeing, planner=planner,
    )  # fmt: skip
    daemon.parts.link._computer = the_computer
    return daemon


@asynccontextmanager
async def running(
    folder: Path, *, clock: Clock = SYSTEM_CLOCK, mac: Mac | None = None, eyes: Eyes | None = None,
    planner: Callable[..., Planner] = AnthropicPlanner,
) -> AsyncIterator[CortexDaemon]:  # fmt: skip
    """From the start until everything has ended. It fails if the daemon fails."""

    daemon = played(folder, clock=clock, mac=mac, eyes=eyes, planner=planner)
    life = asyncio.create_task(daemon.run())
    try:
        await until(lambda: daemon.is_ready or life.done(), within=20)
        yield daemon
    finally:
        await daemon.stop()
        await life


__all__ = ["Wire", "a_free_port", "played", "running"]
