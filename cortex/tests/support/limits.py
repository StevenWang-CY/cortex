"""The two limits of a person, for the tests of whoever goes by them. Nothing is written down.

How they hold over restarts, sleep and several Macs is a matter of ``cortex.link.service``, and is
tested there.
"""

from __future__ import annotations

from cortex.application.clock import Clock
from cortex.libs.ports.spending import NotKept, Spent, Verdict
from cortex.link.purse import two_purses
from cortex.link.shared import INTERRUPTIONS, MONEY

_NO_LIMIT = 1 << 53


class Limits:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._purses = two_purses(request_ceiling=1)
        self._limits: dict[str, int | None] = {INTERRUPTIONS: 0, MONEY: 0}
        self.against = ""
        """What another Mac of this person has against a word here."""
        self.broken = False
        """The disk is full."""

    def set_limits(self, *, an_hour: int | None, micros: int | None) -> None:
        self._limits = {INTERRUPTIONS: an_hour, MONEY: micros}

    def may_speak(self) -> Verdict:
        left = self._purses[INTERRUPTIONS].left(self._now(), self._whole(INTERRUPTIONS))
        why = self.against or ("" if left else "enough")
        return Verdict(not why, why)

    async def speak(self, kind: str) -> Verdict:
        verdict = self.may_speak()
        if verdict.may and self.broken:
            return Verdict(False, "not kept")
        if verdict.may:
            self._purses[INTERRUPTIONS].spend(1, self._now(), self._whole(INTERRUPTIONS))
        return verdict

    def fits(self, micros: int) -> Verdict:
        may = micros <= self._purses[MONEY].left(self._now(), self._whole(MONEY))
        return Verdict(may, "" if may else self.against or "enough")

    async def reserve(self, micros: int) -> bool:
        if self.broken:
            raise NotKept
        return self._purses[MONEY].spend(max(1, micros), self._now(), self._whole(MONEY))

    async def settle(self, reserved: int, micros: int) -> None:
        self._purses[MONEY].correct(max(1, reserved), micros, self._now())

    def spent(self) -> Spent:
        return Spent(self._purses[MONEY].recent(self._now()), self._limits[MONEY])

    def _whole(self, name: str) -> int:
        limit = self._limits[name]
        return _NO_LIMIT if limit is None else limit

    def _now(self) -> int:
        return self._clock.continuous_ns() // 1_000_000


__all__ = ["Limits"]
