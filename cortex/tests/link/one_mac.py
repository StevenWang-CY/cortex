"""Cortex on a Mac that is played, in a process of its own, for a test that kills it.

    python -m cortex.tests.link.one_mac <folder> <port> <port of the socket>

The daemon is the one that people run, from its ports to its database. Its home is the folder, its
Keychain is a file in there, and nobody sits at the Mac until a line on standard input says so.
What somebody does comes in as JSON, one line each, and each line is answered with one.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
from pathlib import Path
from typing import Any

from cortex.application.clock import SystemClock
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.libs.ports.mac import Mac, Opens
from cortex.libs.utils.hardware import Computer
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.eyes import PlayedEyes


class Ahead(SystemClock):
    """The real time, and whatever somebody lets pass or sleep beside it."""

    __slots__ = ()
    passed_ms = 0
    slept_ms = 0

    def unix_ms(self) -> int:
        return super().unix_ms() + Ahead.passed_ms + Ahead.slept_ms

    def monotonic_ns(self) -> int:
        return super().monotonic_ns() + Ahead.passed_ms * 1_000_000

    def continuous_ns(self) -> int:
        return super().continuous_ns() + (Ahead.passed_ms + Ahead.slept_ms) * 1_000_000


class Played(Mac):
    """Says how long ago somebody has touched it."""

    def __init__(self) -> None:
        self.idle: float | None = None
        """Nobody can be there, because the screen is locked."""

    def since_input(self) -> float | None:
        return self.idle

    def since_hands(self) -> float | None:
        return self.idle

    def in_use(self) -> bool:
        return self.idle is not None

    def in_front(self) -> str:
        return ""

    def listeners(self) -> frozenset[str] | None:
        return frozenset()

    def something_plays(self) -> bool:
        return False

    def front_plays(self) -> bool:
        return False

    def others_see_it(self) -> bool:
        return False

    def is_covered(self) -> bool:
        return False

    def about(self, program: str) -> tuple[str, Opens]:
        return "", "neither"


class InAFile:
    """Stands where the Keychain does."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self, name: str) -> str | None:
        found = self._all().get(name)
        return None if found is None else str(found)

    def says_more_now(self, name: str) -> bool:
        return False

    def keep(self, name: str, secret: str) -> None:
        self._write({**self._all(), name: secret})

    def forget(self, name: str) -> None:
        self._write({known: secret for known, secret in self._all().items() if known != name})

    def _all(self) -> dict[str, Any]:
        return dict(json.loads(self._path.read_text())) if self._path.exists() else {}

    def _write(self, secrets: dict[str, Any]) -> None:
        there = self._path.with_suffix(".new")
        there.write_text(json.dumps(secrets))
        there.replace(self._path)


async def live(folder: Path, port: int, ws_port: int) -> None:
    played = Played()
    daemon = CortexDaemon(
        CortexConfig(
            storage=StorageConfig(path=str(folder / "storage")),
            api=APIConfig(port=port, ws_port=ws_port),
        ),
        clock=Ahead(), mac=played, camera=lambda *_: PlayedEyes(), secrets=InAFile(folder / "keys"),
    )  # fmt: skip
    link = daemon.parts.link
    link._computer = lambda: Computer(folder.name, "Apple M4")
    link._mark._stays_here = lambda path: None  # Time Machine need not hear of it.

    async def do(what: dict[str, Any]) -> object:
        """What somebody does, or macOS."""

        if "idle" in what:
            played.idle = what["idle"]
            link.look_now()
        if "passes" in what:
            Ahead.passed_ms += round(what["passes"] * 1000)
            link.look_now()
        if "sleeps" in what:
            Ahead.slept_ms += round(what["sleeps"] * 1000)
        if what.get("speaks"):
            return [(verdict := await link.speak()).may, verdict.why]
        may, status = link.may_speak(), link.status()
        return {
            "may": may.may, "why": may.why, "paused": daemon.parts.quiet.paused,
            "unsent": status.unsent, "connected": status.connected,
            "holds": status.macs[0].speaks, "marks": len(link.state.marks),
            "goal": daemon.parts.goals.title, "brought": link.brought,
        }  # fmt: skip

    loop = asyncio.get_running_loop()

    def listen() -> None:
        for line in sys.stdin:
            done = asyncio.run_coroutine_threadsafe(do(json.loads(line)), loop)
            print(json.dumps(done.result(20)), flush=True)
        # Whoever ran the test is gone.
        loop.call_soon_threadsafe(daemon._over.set)

    threading.Thread(target=listen, daemon=True).start()
    await daemon.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    asyncio.run(live(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))
