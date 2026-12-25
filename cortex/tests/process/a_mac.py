"""Cortex on a Mac that is played, in a process of its own that a test can kill at any moment.

    python -m cortex.tests.process.a_mac <folder> <port> <port of the socket>

The daemon is the one that people run, from its ports to its database. Its home is the folder, its
Keychain is a file in there, and nobody sits at the Mac until a line on standard input says so. What
somebody does comes in as JSON, one line each, and each line is answered with one.

Its clocks are those of this computer, and beside them whatever a test has let pass, sleep or be set.
``CORTEX_TEST_CLOCK`` tells that to the next process. ``CORTEX_TEST_WAY`` is a port: whatever is
dialled goes there, under the name it was dialled by. With ``CORTEX_TEST_SOON`` whoever wants to try
once more waits for a tenth of the time.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import sys
import threading
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from cortex.application.clock import SystemClock
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.libs.schemas.intervention import InterventionPlan, MicroStep, SuggestedAction, UIPlan
from cortex.libs.utils.hardware import Computer
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link import connection, shared_json
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.card import Suggestion
from cortex.storage import unwritten
from cortex.storage.database import StorageError
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import PlayedMac


class Beside(SystemClock):
    """The real time, and beside it what a test has let pass, sleep, or be set. In milliseconds."""

    __slots__ = ()
    passed = slept = set_by = 0

    def unix_ms(self) -> int:
        return super().unix_ms() + Beside.passed + Beside.slept + Beside.set_by

    def monotonic_ns(self) -> int:
        return super().monotonic_ns() + Beside.passed * 1_000_000

    def continuous_ns(self) -> int:
        return super().continuous_ns() + (Beside.passed + Beside.slept) * 1_000_000


class InAFile:
    """Stands where the Keychain does. While there is a file ``locked`` beside it, it says nothing."""

    def __init__(self, path: Path) -> None:
        self._path, self._locked = path, path.with_name("locked")

    def read(self, name: str) -> str | None:
        found = self._all().get(name)
        return None if found is None else str(found)

    def says_more_now(self, name: str) -> bool:
        return not self._locked.exists()

    def keep(self, name: str, secret: str) -> None:
        self._write({**self._all(), name: secret})

    def forget(self, name: str) -> None:
        self._write({known: secret for known, secret in self._all().items() if known != name})

    def _all(self) -> dict[str, Any]:
        if self._locked.exists():
            raise KeychainSilent("locked")
        return dict(json.loads(self._path.read_text())) if self._path.exists() else {}

    def _write(self, secrets: Mapping[str, Any]) -> None:
        there = self._path.with_suffix(".new")
        there.write_text(json.dumps(secrets))
        there.replace(self._path)


class AMac:
    """Everything that a line on standard input can ask for is a method of the same name."""

    def __init__(self, folder: Path, port: int, ws_port: int) -> None:
        self.clock = clock = Beside()
        self.mac = PlayedMac(clock)  # type: ignore[arg-type]
        self.mac.locked = True
        self.daemon = CortexDaemon(
            CortexConfig(
                storage=StorageConfig(path=str(folder / "storage")),
                api=APIConfig(port=port, ws_port=ws_port),
            ),
            clock=clock, mac=self.mac, camera=lambda *_: PlayedEyes(), secrets=InAFile(folder / "keys"),
        )  # fmt: skip
        self.parts = self.daemon.parts
        self.parts.link._computer = lambda: Computer(folder.name, "Apple M4")
        self.parts.link._mark._stays_here = lambda path: None  # Time Machine need not hear of it.

    async def do(self, what: Mapping[str, Any]) -> object:
        done: object = None
        for name, about in what.items():
            done = await getattr(self, name)(about)
        return done

    # -- what somebody does, or macOS ----------------------------------------------

    async def idle(self, seconds: float | None) -> None:
        """Nobody has touched it for so long. ``None``: the screen is locked."""

        self.mac.locked = seconds is None
        if seconds is not None:
            self.mac.was_left(seconds)
        self.parts.link.look_now()

    async def passes(self, seconds: float) -> None:
        Beside.passed += round(seconds * 1000)
        self._time_has_passed()

    async def sleeps(self, seconds: float) -> None:
        Beside.slept += round(seconds * 1000)

    async def is_set(self, seconds: float) -> None:
        """Somebody sets the clock on the wall, by so much. Cortex hears of that from its app."""

        Beside.set_by += round(seconds * 1000)

    async def works(self, minutes: float) -> None:
        """Somebody is at this Mac for so long, and rests their hands whenever Cortex looks."""

        self.mac.locked = False
        for _ in range(max(1, round(minutes * 6))):
            Beside.passed += 10_000
            self.mac.was_left(5)
            self.parts.day.look()
            self.parts.sessions.look()
            for look in (self.parts.suggestions.look, self.parts.card.tend):
                with suppress(StorageError):  # As in the loops of the daemon.
                    await look()
        self._time_has_passed()

    def _time_has_passed(self) -> None:
        """Whoever waits for a moment would have woken up by now."""

        self.parts.link.look_now()
        self.parts.quiet._news.set()
        self.parts.today.look_now()

    # -- what Cortex does ------------------------------------------------------------

    async def speaks(self, _: object) -> object:
        """It would like to say something, and asks whoever keeps the limit."""

        verdict = await self.parts.link.limits.speak()
        return [verdict.may, verdict.why]

    async def offers(self, page: str) -> object:
        """It would like to open this page, and asks everybody who could have something against that.
        Answers why it has not said so, or nothing."""

        step = SuggestedAction(action_type="open_url", target=page, label=page)
        plan = InterventionPlan(
            level="overlay_only", headline="The same error for eight minutes", situation_summary="",
            primary_focus=page, micro_steps=[MicroStep.model_validate({"text": "Look at it"})],
            ui_plan=UIPlan.model_validate({}), suggested_actions=[step],
        )  # fmt: skip
        manifest = build_action_manifest(plan, consent_policy=self.daemon.desk.policy, clock=self.clock)
        ask = self.parts.suggestions._gate.speak
        return await self.parts.card.offer(Suggestion("adrift", manifest, plan), ask)

    # -- what it knows ---------------------------------------------------------------

    async def tells(self, _: object = None) -> object:
        """How it stands, in short."""

        parts, link = self.parts, self.parts.link
        may, status, quiet = link.limits.may_speak(), link.status(), parts.quiet.now
        return {
            "may": may.may, "why": may.why, "paused": parts.quiet.paused,
            "quiet": None if quiet is None else quiet.kind, "goal": parts.goals.title,
            "connected": status.connected, "unsent": status.unsent, "brought": link.brought,
            "holds": status.macs[0].speaks, "marks": len(link.state.marks),
        }  # fmt: skip

    async def knows(self, _: object = None) -> object:
        """All that the Macs agree on, as far as this one has heard, and its own days."""

        days = await self.parts.day.all()
        return {
            "mac": self.parts.link.mac, "state": shared_json.to_json(self.parts.link.state),
            "days": {day.isoformat(): page.to_json() for day, page in days.items()},
        }  # fmt: skip

    async def records(self, _: object = None) -> object:
        """What stands in the journal about each change, by its name."""

        kept = await self.daemon.home.database.read(
            lambda db: db.execute(
                "SELECT intervention_id, lifecycle_state FROM intervention_transactions"
            ).fetchall()
        )
        return {str(name): state for name, state in kept}


def _goes_by(port: int) -> None:
    """Whatever this process dials goes to this port, and is called as it was."""

    class ByThere(connection._Dial):
        def __init__(self, uri: str, **more: Any) -> None:
            super().__init__(uri, host="127.0.0.1", port=port, **more)

    connection._Dial = ByThere  # type: ignore[misc]


def _soon() -> None:
    connection.Patience.next = lambda self: random.uniform(0.05, 0.3)  # type: ignore[method-assign]
    unwritten.AGAIN = 2.0  # type: ignore[misc]


async def live(folder: Path, port: int, ws_port: int) -> None:
    mac, loop = AMac(folder, port, ws_port), asyncio.get_running_loop()

    def listen() -> None:
        for line in sys.stdin:
            done = asyncio.run_coroutine_threadsafe(mac.do(json.loads(line)), loop)
            try:
                answer = {"done": done.result(45)}
            except Exception as error:
                answer = {"error": f"{type(error).__name__}: {error}"}
            print(json.dumps(answer), flush=True)
        # Whoever ran the test is gone.
        loop.call_soon_threadsafe(mac.daemon._over.set)

    threading.Thread(target=listen, daemon=True).start()
    await mac.daemon.run()


def main() -> None:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    beside = json.loads(os.environ.get("CORTEX_TEST_CLOCK", "[0, 0, 0]"))
    Beside.passed, Beside.slept, Beside.set_by = beside
    if way := os.environ.get("CORTEX_TEST_WAY"):
        _goes_by(int(way))
    if os.environ.get("CORTEX_TEST_SOON"):
        _soon()
    asyncio.run(live(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))


if __name__ == "__main__":
    main()
