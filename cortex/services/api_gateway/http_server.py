"""The HTTP server. It sleeps until somebody asks it something.

uvicorn looks ten times a second whether it is to stop, and writes the date anew every second
for a header that nobody reads. That would be most of what Cortex does all day. So this one is
told when it is enough.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
from collections.abc import Iterator

import uvicorn
from fastapi import FastAPI

FINISHES_WITHIN = 2
"""Seconds that an answer which is under way may still take once it is enough."""


class HttpServer(uvicorn.Server):
    """:meth:`answer` runs until :meth:`enough` is called."""

    def __init__(self, app: FastAPI) -> None:
        super().__init__(
            uvicorn.Config(
                app, lifespan="off", ws="none", log_config=None, access_log=False,
                date_header=False, server_header=False,
                timeout_graceful_shutdown=FINISHES_WITHIN,
            )
        )  # fmt: skip
        self._told = asyncio.Event()

    async def answer(self, door: socket.socket) -> None:
        """Answer whoever asks at this door, which somebody else has opened."""

        await self.serve(sockets=[door])

    def enough(self) -> None:
        self.should_exit = True
        self._told.set()

    async def main_loop(self) -> None:
        await self.on_tick(0)
        await self._told.wait()

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        """The daemon hears them, and ends this together with everything else."""

        yield


__all__ = ["HttpServer"]
