"""Cortex on a Mac that is played: its clock, its camera, what is in front, and who is there.

The daemon is real, with everybody in it, its server, its journal and its database. Its
loops do not run, so that nothing happens by itself: a test lets time pass, and looks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import CortexConfig, StorageConfig
from cortex.services.llm_engine import LLMClient, NoPlanner
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.suggestions import LOOK
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.programs import Surface, Window, until


class Mac:
    """``config`` names parts of the configuration that are to be other than usual. With the
    ``clock`` of another one this is the same Mac, on which Cortex was started again. ``claude``
    is asked once somebody has switched that on."""

    def __init__(
        self, folder: Path, *, clock: FakeClock | None = None, claude: LLMClient | None = None,
        **config: Any,
    ) -> None:  # fmt: skip
        self.clock = clock or FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        if clock is not None:
            clock.restart()
        self.played = PlayedMac(self.clock)
        self.eyes = PlayedEyes()
        self.touched: float | None = 5.0
        """So many seconds ago somebody has touched it, whenever Cortex looks. ``None`` if
        nobody does any more."""
        self.window = Window()
        self.daemon = CortexDaemon(
            CortexConfig(storage=StorageConfig(path=str(folder)), **config),
            clock=self.clock, mac=self.played, camera=lambda *_: self.eyes,
            planner=lambda *_, **__: claude or NoPlanner(),
        )  # fmt: skip
        self.parts = self.daemon.parts
        self._there: list[Surface] = []

    async def begins(self, *surfaces: Surface) -> None:
        """Cortex starts, and then the desktop and these connect to it."""

        await self.daemon.take_up()
        for surface in (self.window, *surfaces):
            await self.comes(surface)

    async def comes(self, surface: Surface) -> None:
        await surface.comes(self.daemon.server)
        self._there.append(surface)

    async def ends(self) -> None:
        """Without a word, as after a power cut. What is written down is there next time."""

        for surface in self._there:
            await surface.goes()
        self._there = []
        await self.daemon.home.database.close()

    # -- the story -------------------------------------------------------

    async def passes(self, seconds: float) -> None:
        """Let time pass, with a look every ten seconds."""

        for _ in range(max(1, round(seconds / LOOK))):
            self.played.wait(LOOK)
            if self.touched is not None:
                self.played.was_left(self.touched)
            self.parts.day.look()
            await self.parts.suggestions.look()
            await self.parts.card.tend()

    async def waits(self, seconds: float) -> None:
        """Let time pass while nobody looks at what is on the screen."""

        self.played.wait(seconds)
        await self.parts.card.tend()

    async def pauses(self, kind: str = "pause", minutes: int | None = None) -> None:
        """The buttons for quiet and pause in the window, and the one that ends them."""

        self.window.say("PAUSE_ACT", kind=kind, minutes=minutes)
        await until(lambda: (self.parts.quiet.now is None) is (kind == "resume"))

    async def switches_claude_on(self) -> None:
        terms = self.daemon.config.llm.privacy.required_consent_revision
        await self.chooses(claude=True, claude_terms=terms)
        await self.parts.claude.ready()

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
