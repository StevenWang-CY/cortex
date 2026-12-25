"""Cortex on a Mac that is played: its clock, its camera, what is in front, and who is there.

The daemon is real, with everybody in it, its server, its journal and its database. Its
loops do not run, so that nothing happens by itself: a test lets time pass, and looks.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from cortex.application.clock import FakeClock
from cortex.application.task_supervisor import TaskGroupName
from cortex.libs.config.settings import CortexConfig, StorageConfig
from cortex.libs.schemas.views import RequestView
from cortex.libs.schemas.ws_message import Identify
from cortex.link.vault import Secrets
from cortex.services.api_gateway.line import Line
from cortex.services.claude import Planner
from cortex.services.keeping.local_time import this_mac
from cortex.services.llm_engine.client import NO_KEY
from cortex.services.presentation.words import Calendar
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.suggestions import LOOK
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.planner import PlayedPlanner
from cortex.tests.support.played import PlayedMac, the_computer
from cortex.tests.support.programs import Surface, Window, until
from cortex.tests.support.socket import settled


class Mac:
    """``config`` names parts of the configuration that are to be other than usual. With the
    ``clock`` of another one this is the same Mac, on which Cortex was started again. ``planner``
    makes whoever asks Claude, once somebody has switched that on. Without it there is no key. One
    that is linked needs ``secrets``. It writes hours as the ``calendar`` says, or as the Mac does
    on which the test runs."""

    def __init__(
        self, folder: Path, *, clock: FakeClock | None = None,
        planner: Callable[..., Planner] | None = None, calendar: Calendar | None = None,
        secrets: Secrets | None = None, **config: Any,
    ) -> None:  # fmt: skip
        self.clock = clock or FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        if clock is not None:
            clock.restart()
        self.played = PlayedMac(self.clock)
        self.eyes = PlayedEyes()
        self.touched: float | None = 12.0
        """So many seconds ago somebody has touched it, whenever Cortex looks. ``None`` if
        nobody does any more. They have looked at what they wrote for a moment, so nothing that
        is about their task has to wait."""
        self.window = Window()
        self.daemon = CortexDaemon(
            CortexConfig(storage=StorageConfig(path=str(folder)), **config),
            clock=self.clock, mac=self.played, camera=lambda *_: self.eyes,
            planner=planner or PlayedPlanner(state=NO_KEY),
            calendar=lambda: calendar or this_mac(), secrets=secrets,
        )  # fmt: skip
        self.parts = self.daemon.parts
        self.parts.link._computer = the_computer
        self._there: list[Surface] = []
        self._welcomed: set[str] = set()
        identify = self.daemon.server._identify

        async def welcome(line: Line, who: Identify) -> None:
            await identify(line, who)
            self._welcomed.add(line.id)

        self.daemon.server._identify = welcome  # type: ignore[method-assign]

    async def begins(self, *surfaces: Surface) -> None:
        """Cortex starts, and then the desktop and these connect to it."""

        await self.daemon.take_up()
        for surface in (self.window, *surfaces):
            await self.comes(surface)

    async def comes(self, surface: Surface) -> None:
        """It has connected, and Cortex has told it how things stand. Only then does it hear what
        comes next, and on a busy machine an hour that is played would be over by that time."""

        self._welcomed.discard(surface.name)
        await surface.comes(self.daemon.server)
        await until(lambda: surface.name in self._welcomed)
        self._there.append(surface)

    async def ends(self) -> None:
        """Without a word, as after a power cut. What is written down is there next time."""

        for surface in self._there:
            await surface.goes()
        self._there = []
        await self.daemon._tasks.cancel(TaskGroupName.BACKGROUND, timeout=1)
        await self.daemon.home.database.close()

    # -- the story -------------------------------------------------------

    async def passes(self, seconds: float) -> None:
        """Let time pass, with a look every ten seconds. Whatever somebody has said before is heard
        first, and in the end everybody has heard what Cortex says."""

        await settled()
        for _ in range(max(1, round(seconds / LOOK))):
            self.played.wait(LOOK)
            if self.touched is not None:
                self.played.was_left(self.touched)
            self.parts.day.look()
            await self.parts.suggestions.look()
            await self.parts.card.tend()
            self.parts.pages.tell()
        await settled()

    async def waits(self, seconds: float) -> None:
        """Let time pass while nobody looks at what is on the screen."""

        self.played.wait(seconds)
        await self.parts.card.tend()

    async def pauses(self, kind: str = "pause", minutes: int | None = None) -> None:
        """The buttons for quiet and pause in the window, and the one that ends them. After it
        everybody has heard of it."""

        quiet = self.parts.quiet
        self.window.say("PAUSE_ACT", kind=kind, minutes=minutes)
        await until(lambda: (quiet.now is None) is (kind == "resume") and quiet.told == quiet.now)
        await settled()

    async def switches_claude_on(self) -> None:
        terms = self.daemon.config.llm.privacy.required_consent_revision
        await self.chooses(claude=True, claude_terms=terms)
        await self.parts.claude.ready()

    async def says_go_ahead(self, *, code: bool = False) -> RequestView:
        """They read an example, with the code in sight or without, and say "Go ahead"."""

        await self.chooses(claude_code=code)
        self.window.say("REQUEST_ACT", act="show")
        example = await self.request("shown")
        self.window.say("REQUEST_ACT", act="go ahead", id=example.id)
        await until(lambda: self.settings["settings"]["claude_ahead"] or self.settings["refused"])
        return example

    async def request(self, phase: str) -> RequestView:
        """What the window says about a request, once it is of this phase."""

        def last() -> dict[str, Any]:
            told = self.window.told("REQUEST_VIEW")
            return told[-1] if told else {}

        await until(lambda: last().get("phase") == phase)
        return RequestView.model_validate(last())

    async def chooses(self, **change: Any) -> dict[str, Any]:
        """A change in the settings that can hold. Returns what the window is told then."""

        self.window.say("SETTINGS_SYNC", change=change)
        await until(lambda: change.items() <= self.settings["settings"].items())
        return self.settings

    @property
    def settings(self) -> dict[str, Any]:
        """What the window knows of the settings."""

        return self.window.told("SETTINGS_SYNC")[-1]


__all__ = ["Mac"]
