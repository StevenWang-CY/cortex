"""Somebody at their Mac for hours: what they do there, and whatever Cortex says to them.

The daemon is real, with its loops, its connections and its database, and time is played. So a card
comes in the very second in which it would have come. Hands are played as well: they write some
words, and rest for a thought.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.libs.schemas.views import DayView, SuggestionView
from cortex.services.parts import Parts
from cortex.services.presentation.words import Calendar
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import Wire, a_free_port
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import CHROME, CODE, ZOOM, PlayedMac
from cortex.tests.support.played_time import PlayedTime
from cortex.tests.support.programs import Browser, Editor, Open, Tab, Window, until

HERE = Calendar(UTC)
MINUTE = 60.0
SHOP = "github.com/mira/shop"

DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")
PAPER = Tab(2, "Parsing expression grammars", "https://arxiv.org/abs/cs/0402001", "paper")
RAIN = Tab(3, "Ten hours of rain", "https://www.youtube.com/watch?v=1", "video")


class Said(NamedTuple):
    """A card, as somebody has read it."""

    at: str
    """'10:12' on that day."""
    title: str
    text: str
    why: tuple[str, ...]
    label: str
    """On the button that does it."""


def at_the_keys(seed: int) -> Iterator[float]:
    """Some words, and then a thought, which may take a while. In seconds from now on."""

    dice, at = random.Random(seed), 0.0
    while True:
        for _ in range(dice.randint(20, 160)):
            at += dice.uniform(0.08, 0.4)
            yield at
        at += dice.choice([2, 3, 4, 5, 6, 8, 10, 14, 25, 40]) * dice.uniform(0.7, 1.3)


def now_and_then(seed: int, least: float, most: float) -> Iterator[float]:
    """A touch after so many seconds at least and at most."""

    dice, at = random.Random(seed), 0.0
    while True:
        at += dice.uniform(least, most)
        yield at


class _Read(Window):
    """The window, with somebody who reads what is new in it."""

    def __init__(self, reads: Callable[[SuggestionView], None]) -> None:
        super().__init__()
        self._reads = reads

    def hear(self, frame: dict[str, Any]) -> None:
        super().hear(frame)
        if frame["type"] == "SUGGESTION_VIEW":
            self._reads(self.card)


class Somebody:
    """``said`` is every card they were shown. What they press on one, ``presses`` says, or they
    leave it alone."""

    def __init__(self, folder: Path, time: PlayedTime, at: datetime) -> None:
        time.clock = FakeClock(wall_unix_ms=round(at.timestamp() * 1000), mono_ns=10**15)
        self.time, self.folder = time, folder
        self.mac, self.eyes = PlayedMac(time.clock), PlayedEyes()
        self.window = _Read(self._reads)
        self.editor = Editor(
            time.clock, "/work/shop/src/parser.py", 22, 58, repository=SHOP, folder="/work/shop"
        )
        self.browser = Browser(time.clock, DOCS, PAPER, RAIN)
        self.said: list[Said] = []
        self.presses: Callable[[Said], str | None] = lambda card: None
        self._shown: set[str] = set()
        self._seed = 0

    async def begins(self) -> None:
        """Cortex starts, and everybody comes."""

        self.daemon = CortexDaemon(
            CortexConfig(
                storage=StorageConfig(path=str(self.folder)),
                api=APIConfig(port=a_free_port(), ws_port=a_free_port()),
            ),
            clock=self.time.clock, mac=self.mac, camera=lambda *_: self.eyes, calendar=lambda: HERE,
        )  # fmt: skip
        self._life = asyncio.create_task(self.daemon.run())
        await until(lambda: self.daemon.is_ready or self._life.done(), within=20)
        wire = Wire(self.daemon)
        for surface in (self.window, self.editor, self.browser):
            await surface.comes(wire)

    async def ends(self) -> None:
        for surface in (self.window, self.editor, self.browser):
            await surface.goes()
        await self.daemon.stop()
        await self._life

    @property
    def parts(self) -> Parts:
        return self.daemon.parts

    @property
    def day(self) -> DayView:
        return self.window.day

    def _reads(self, view: SuggestionView) -> None:
        if view.phase != "proposed" or view.id in self._shown or view.main is None:
            return
        self._shown.add(view.id)
        at = HERE.clock(self.time.clock.unix_ms())
        self.said.append(Said(at, view.title, view.text, view.why, view.main.label))
        if (act := self.presses(self.said[-1])) is not None:
            asyncio.get_running_loop().call_later(5, self._press, act, view)

    def _press(self, act: str, view: SuggestionView) -> None:
        self.window.say(
            "SUGGESTION_ACT", id=view.id, act=act, manifest_sha256=view.manifest_sha256,
            step_ids=view.step_ids, request_id=f"press_{len(self.said)}",
        )  # fmt: skip

    # -- what they do ----------------------------------------------------

    async def writes(self, minutes: float) -> None:
        """At the keys. In the editor they save every few minutes."""

        self._hands(at_the_keys(self._seed))
        dice, left = random.Random(self._seed), minutes * MINUTE
        while left > 0:
            await self.time.passes(step := min(left, dice.uniform(2.5, 6) * MINUTE))
            if (left := left - step) > 0 and self.mac.front == CODE:
                self.editor.says_step("saved")

    async def reads(self, minutes: float) -> None:
        self._hands(now_and_then(self._seed, 6, 55))
        await self.time.passes(minutes * MINUTE)

    async def watches(self, minutes: float) -> None:
        self._hands(now_and_then(self._seed, 120, 420))
        await self.time.passes(minutes * MINUTE)

    async def sits_still(self, minutes: float) -> None:
        """Touches nothing, and the display stays on. Nobody can see whether they are there."""

        self._hands(iter(()))
        await self.time.passes(minutes * MINUTE)

    async def is_away(self, minutes: float) -> None:
        self._hands(iter(()))
        self.mac.locked = True
        await self.time.passes(minutes * MINUTE)
        self.mac.locked = False
        self.mac.is_typed_on()

    async def is_on_a_call(self, minutes: float, *, listens: bool = False) -> None:
        """Whoever only listens touches nothing."""

        self.goes_to(ZOOM)
        self.mac.on_a_call = True
        self._hands(iter(()) if listens else now_and_then(self._seed, 6, 55))
        await self.time.passes(minutes * MINUTE)
        self.mac.on_a_call = False

    def goes_to(self, program: str, page: Tab | None = None) -> None:
        before, self.mac.front = self.mac.front, program
        if before == CODE != program:
            self.editor.comes_to_the_front(gone=True)
        elif before == CHROME != program:
            self.browser.comes_to_the_front()
        if program == CODE:
            self.editor.comes_to_the_front()
        elif program == CHROME and page is not None:
            self.browser.comes_to_the_front(page.title)

    def opens(self, path: str, line: int) -> None:
        """This file of the shop, in the editor."""

        self.editor.file = Open(f"/work/shop/{path}", line - 18, line + 18)
        self.goes_to(CODE)

    def runs_into(self, message: str, line: int) -> None:
        self.editor.finds(message, line, source="Pyright", code="reportCallIssue")

    def _hands(self, seconds: Iterator[float]) -> None:
        self._seed += 1
        self.mac.is_used_at(seconds)


__all__ = [
    "DOCS", "HERE", "MINUTE", "PAPER", "RAIN", "SHOP", "ZOOM", "Said", "Somebody", "at_the_keys",
    "now_and_then",
]  # fmt: skip
