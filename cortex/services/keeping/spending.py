"""How often Cortex has spoken in any hour, and what it has spent in any 24, on one Mac.

What was used counts by a clock that nobody sets and that goes on during sleep. So neither
a new day, nor another time zone, nor a restart fills a limit up again.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.spending import MICROS, NotKept, Spent, Verdict
from cortex.libs.ports.store import Store
from cortex.link.purse import two_purses
from cortex.link.shared import INTERRUPTIONS, MONEY
from cortex.services.keeping.record import Record

logger = logging.getLogger(__name__)

_NO_LIMIT = 1 << 53


class OneMac:
    """The limits of a Mac that is linked to no other: all of each is its own.

    If a use cannot be written down, there is none. Otherwise a restart would hand out the
    same again. ``older`` is the file in which versions up to 0.6 added up the cost.
    """

    def __init__(self, store: Store, clock: Clock, *, older: Path | None = None) -> None:
        self._clock = clock
        self._older = older
        self._record = Record(store, "spending", self._to_json)
        self._purses = two_purses(request_ceiling=1)
        self._limits: dict[str, int | None] = {INTERRUPTIONS: 0, MONEY: 0}

    def set_limits(self, *, an_hour: int | None, micros: int | None) -> None:
        """``None`` is no limit. Until this is called, nothing may be used."""

        self._limits = {INTERRUPTIONS: an_hour, MONEY: micros}

    async def load(self) -> None:
        kept = await self._record.read()
        if kept:
            ago = self._elapsed(kept)
            for name, purse in self._purses.items():
                purse.remember(kept["purses"][name], ago, self._steady())
        elif self._older is not None:
            if today := _spent_today(self._older, self._clock.unix_ms()):
                self._purses[MONEY].spend(today, self._steady(), _NO_LIMIT)
            if await self._record.write():
                self._older.unlink(missing_ok=True)

    # -- the port ----------------------------------------------------------

    def may_speak(self) -> Verdict:
        return Verdict(True) if self._left(INTERRUPTIONS) >= 1 else Verdict(False, "enough")

    async def speak(self, kind: str) -> Verdict:
        if not self._take(INTERRUPTIONS, 1):
            return Verdict(False, "enough")
        return Verdict(True) if await self._kept(INTERRUPTIONS, 1) else Verdict(False, "not kept")

    async def reserve(self, micros: int) -> bool:
        units = max(1, micros)
        if not self._take(MONEY, units):
            return False
        if not await self._kept(MONEY, units):
            raise NotKept
        return True

    async def settle(self, reserved: int, micros: int) -> None:
        self._purses[MONEY].correct(max(1, reserved), micros, self._steady())
        await self._record.write()

    def spent(self) -> Spent:
        return Spent(self._purses[MONEY].recent(self._steady()), self._limits[MONEY])

    # -- the purses --------------------------------------------------------

    def _whole(self, name: str) -> int:
        limit = self._limits[name]
        return _NO_LIMIT if limit is None else limit

    def _left(self, name: str) -> int:
        return self._purses[name].left(self._steady(), self._whole(name))

    def _take(self, name: str, units: int) -> bool:
        return self._purses[name].spend(units, self._steady(), self._whole(name))

    async def _kept(self, name: str, units: int) -> bool:
        """Write down what was taken just now, or give it back."""

        if await self._record.write():
            return True
        self._purses[name].correct(units, 0, self._steady())
        return False

    def _steady(self) -> int:
        return self._clock.continuous_ns() // 1_000_000

    def _to_json(self) -> dict[str, Any]:
        steady = self._steady()
        return {
            "boot": self._clock.machine_boot, "steady": steady, "wall": self._clock.unix_ms(),
            "purses": {name: purse.to_json(steady) for name, purse in self._purses.items()},
        }  # fmt: skip

    def _elapsed(self, kept: Mapping[str, Any]) -> int | None:
        """How long ago this was written, or ``None`` if nobody can tell.

        After a new start of the Mac only the clock on the wall knows how long it was
        off, unless it was set back meanwhile.
        """

        boot = self._clock.machine_boot
        if boot and kept["boot"] == boot:
            return max(0, self._steady() - int(kept["steady"]))
        off_for = self._clock.unix_ms() - int(kept["wall"])
        return off_for if off_for >= 0 else None


def _spent_today(ledger: Path, now: int) -> int:
    """What an older version had written down for today, in millionths of a dollar."""

    try:
        days = json.loads(ledger.read_text(encoding="utf-8"))
        days = days.get("days", days)
        today = datetime.fromtimestamp(now / 1000).date().isoformat()
        return round(float(days.get(today, {}).get("total_usd", 0.0)) * MICROS)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, AttributeError, TypeError) as error:
        logger.warning("What was spent before the update cannot be read: %s", error)
        return 0


__all__ = ["OneMac"]
