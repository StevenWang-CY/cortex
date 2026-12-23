"""Until when nobody is to be spoken to, and until when nothing is measured.

There is one answer to both questions, for everybody who asks. ``quiet`` holds back
suggestions: somebody has just said "Not now", or it is one of the quiet hours of their
week. A ``pause`` stops every sensor as well. ``day`` is a pause until the next morning,
because work is over.

Whatever has an end is over as soon as one of two clocks says so: the one on the wall,
which can be set, or the one that nobody sets and that goes on while the Mac sleeps. Both
the request and its end outlive a restart of Cortex and of the Mac.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from cortex.application.clock import Clock
from cortex.application.pace import next_look, wait_until
from cortex.libs.ports.store import Store
from cortex.libs.schemas.views import PauseAct
from cortex.link.shared import Pause
from cortex.services.keeping.record import Record
from cortex.services.keeping.week import Week, quiet_time
from cortex.services.presentation.hours import next_morning
from cortex.services.presentation.words import MINUTE_MS, Calendar

logger = logging.getLogger(__name__)

NOT_NOW = 15
"""Minutes. Whoever turns one suggestion down does not want the next one either."""
LOOK = 30.0
"""Seconds. A timer stands still while the Mac sleeps, so nobody waits for one for long."""


@dataclass(frozen=True, slots=True)
class _Asked:
    """What somebody asked for, and how much of it is left by the clock nobody sets."""

    pause: Pause
    ends: int | None
    """On that clock."""


class Quiet:
    """Holds what was asked for, and says so to whoever asks.

    ``changed`` is called whenever the answer is another one, also when something has
    ended by itself. ``older`` is the file in which versions up to 0.6 kept a pause.
    """

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        changed: Callable[[], None],
        *,
        older: Path | None = None,
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._changed = changed
        self._older = older
        self._record = Record(store, "quiet", self._to_json)
        self._asked: _Asked | None = None
        self._week: Week = {}
        self._said: Pause | None = None
        """What everybody was told last."""
        self._news = asyncio.Event()

    # -- questions ---------------------------------------------------------

    @property
    def now(self) -> Pause | None:
        """What holds at this moment, or nothing."""

        asked = self._in_force()
        if asked is not None and asked.kind != "quiet":
            return asked
        hours = self._hours()
        if asked is None or hours is None:
            return asked or hours
        return asked if asked.until is None or asked.until >= (hours.until or 0) else hours

    @property
    def on(self) -> bool:
        """Nobody is to be spoken to."""

        return self.now is not None

    @property
    def paused(self) -> bool:
        """Nothing is to be measured either."""

        asked = self._in_force()
        return asked is not None and asked.kind != "quiet"

    # -- requests ----------------------------------------------------------

    async def press(self, act: PauseAct) -> None:
        """Somebody pressed Pause or Resume. The last press counts."""

        if act.kind == "resume":
            await self.resume()
        else:
            await self.hold(act.kind, act.minutes)

    async def hold(self, kind: str, minutes: int | None = None) -> None:
        now = self._clock.unix_ms()
        until = None if minutes is None else now + minutes * MINUTE_MS
        if kind == "day":
            until = next_morning(now, self._calendar())
        await self.take(Pause(kind, now, until))

    async def not_now(self) -> None:
        """Somebody turned a suggestion down. Whatever holds for longer still does."""

        held, until = self.now, self._clock.unix_ms() + NOT_NOW * MINUTE_MS
        if held is None or (held.until is not None and held.until < until and not self.paused):
            await self.hold("quiet", NOT_NOW)

    async def take(self, pause: Pause) -> None:
        """From now on this holds, whoever made it, instead of what held before."""

        self._asked = self._begin(pause)
        self._tell()
        await self._record.write()

    async def resume(self) -> None:
        """Whatever was asked for is over. The quiet hours of the week are not."""

        self._asked = None
        self._tell()
        await self._record.write()

    def set_week(self, week: Week) -> None:
        self._week = week
        self._tell()

    # -- time --------------------------------------------------------------

    async def load(self) -> None:
        """Go on with what was asked for before Cortex was started again."""

        kept = await self._record.read()
        if kept:
            self._asked = self._from_json(kept)
        elif self._older is not None and _was_paused(self._older):
            self._asked = self._begin(Pause("pause", self._clock.unix_ms()))
            if await self._record.write():
                self._older.unlink(missing_ok=True)
        self._tell()

    async def look(self) -> None:
        """Notice what has ended, or begun, by itself."""

        ended = self._asked is not None and self._in_force() is None
        if ended:
            self._asked = None
        self._tell()
        if ended:
            await self._record.write()

    async def run(self) -> NoReturn:
        clock = asyncio.get_running_loop().time
        while True:
            await self.look()
            self._news.clear()
            held = self.now
            if held.until is None if held else not self._week:
                # Nothing begins or ends by itself.
                await self._news.wait()
                continue
            at = next_look(LOOK, clock())
            if held is not None and held.until is not None:
                at = min(at, clock() + max(0, held.until - self._clock.unix_ms()) / 1000 + 0.01)
            await wait_until(at, self._news)

    def _hours(self) -> Pause | None:
        if not self._week:
            return None
        return quiet_time(self._week, self._clock.unix_ms(), self._calendar())

    def _in_force(self) -> Pause | None:
        if self._asked is None:
            return None
        pause, ends = self._asked.pause, self._asked.ends
        if ends is not None and self._steady() >= ends:
            return None
        return pause if pause.covers(self._clock.unix_ms()) else None

    def _begin(self, pause: Pause) -> _Asked:
        if pause.until is None:
            return _Asked(pause, None)
        return _Asked(pause, self._steady() + pause.until - self._clock.unix_ms())

    def _steady(self) -> int:
        return self._clock.continuous_ns() // 1_000_000

    def _tell(self) -> None:
        held = self.now
        self._news.set()
        if held != self._said:
            self._said = held
            self._changed()

    # -- on the disk -------------------------------------------------------

    def _to_json(self) -> dict[str, Any]:
        if self._asked is None:
            return {"kind": None}
        pause, ends = self._asked.pause, self._asked.ends
        left = None if ends is None else ends - self._steady()
        return {
            "kind": pause.kind, "since": pause.since, "until": pause.until, "by": pause.by,
            "boot": self._clock.machine_boot, "ends": ends, "left": left,
        }  # fmt: skip

    def _from_json(self, kept: Mapping[str, Any]) -> _Asked | None:
        """Only the clock on the wall can tell how long a Mac was off. If it was set back
        meanwhile, nothing lasts longer than it still had to."""

        if kept["kind"] is None:
            return None
        pause = Pause(kept["kind"], kept["since"], kept["until"], kept["by"])
        boot = self._clock.machine_boot
        if pause.until is None or (boot and kept["boot"] == boot):
            return _Asked(pause, kept["ends"])
        left = min(kept["left"], pause.until - self._clock.unix_ms())
        again = Pause(pause.kind, pause.since, self._clock.unix_ms() + left, pause.by)
        return self._begin(again)


def _was_paused(path: Path) -> bool:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as error:
        logger.warning("Whether Cortex was paused cannot be read: %s", error)
        return False
    return isinstance(kept, dict) and kept.get("quiet_mode_indefinite") is True


__all__ = ["LOOK", "NOT_NOW", "Quiet"]
