"""Spending limits that hold on every Mac together, even out of touch.

A limit such as "six interruptions an hour" belongs to a person, not to a Mac.
Asking for permission each time would make a Mac on a train useless, and
trusting each Mac with the whole limit would double it. So the limit is cut
into shares ahead of time (escrow; O'Neil, 1986). Each Mac spends freely inside
its own share, and the shares never add up to more than the whole.

A share is a rate: so much in any window of a given length. It is good until a
moment this Mac can check alone. Lowering a share takes effect here first and
is reported afterwards; raising one waits for the relay.

A Mac asks for what it has used and a little more, not for all there is. A Mac
that vanishes without a word then takes only that little with it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from cortex.link.floor import MARGIN
from cortex.link.shared import DAY_MS, HOUR_MS, INTERRUPTIONS, MONEY
from cortex.link.stamps import Instant

NO_LIMIT = 1 << 53
_MAX_USED = 60
_MINUTE_MS = 60_000


@dataclass(slots=True)
class Purse:
    """This Mac's share of one limit."""

    name: str
    window_ms: int
    step: int = 1
    """The most a single use can cost. A Mac at work keeps this much in hand."""
    units: int = 0
    good_until: int = 0
    used: list[list[int]] = field(default_factory=list)
    """What was spent, as ``[units, when]`` on the clock that counts sleep."""
    number: int = 0
    _asked: tuple[int, int, int, int] | None = None
    """The latest request, until it is answered: its number, when it was sent, how much this Mac wants
    and for how long."""

    # -- spending ----------------------------------------------------------

    def recent(self, steady_ms: int) -> int:
        """What this Mac spent within one window ending now."""

        return sum(units for units, at in self.used if at > steady_ms - self.window_ms)

    def left(self, steady_ms: int, whole: int | None = None) -> int:
        """How much may still be spent now.

        A Mac that is not linked to any other passes the ``whole`` limit: all
        of it is its own.
        """

        if whole is None:
            whole = self.units if steady_ms < self.good_until else 0
        return max(0, whole - self.recent(steady_ms))

    def spend(self, units: int, steady_ms: int, whole: int | None = None) -> bool:
        """Take from the share. Keep the purse before acting on the answer."""

        if units < 1 or units > self.left(steady_ms, whole):
            return False
        self._note(units, steady_ms)
        return True

    def correct(self, reserved: int, cost: int, steady_ms: int) -> None:
        """Replace what was set aside with what it really cost, even if more."""

        if cost > reserved:
            self._note(cost - reserved, steady_ms)
            return
        spare = reserved - cost
        for part in reversed(self.used):
            taken = min(part[0], spare)
            part[0] -= taken
            spare -= taken
        self._forget_old(steady_ms)

    # -- the share ---------------------------------------------------------

    def wanted(self, whole: int, steady_ms: int) -> int:
        """What a Mac at work should hold: what it used, and one step more.

        Only while it is at work. A share is a rate, so a Mac that kept what it
        used would hold it for the next hour as well, long after the person has
        moved on.
        """

        return min(whole, self.recent(steady_ms) + self.step)

    def ask(self, want: int, whole: int, hold_ms: int, steady_ms: int) -> dict[str, Any]:
        """Ask for a share of ``want``. A smaller one is adopted at once.

        The relay hears to the minute when something was used, which counts it a
        little longer, and not to the second when Cortex spoke.
        """

        self.units = min(self.units, want)
        self._forget_old(steady_ms)
        self.number += 1
        self._asked = self.number, steady_ms, want, hold_ms
        return {
            "op": "share",
            "purse": self.name,
            "window_ms": self.window_ms,
            "hold_ms": hold_ms,
            "want": want,
            "limit": whole,
            "used": [
                [units, max(0, steady_ms - at) // _MINUTE_MS * _MINUTE_MS] for units, at in self.used
            ],
            "n": self.number,
        }

    def hear(self, message: Mapping[str, Any]) -> bool:
        """Take in the relay's answer. Only the answer to the latest request counts, and nobody is
        given more than they have asked for."""

        if self._asked is None or self._asked[0] != int(message["n"]):
            return False
        _, sent, want, hold_ms = self._asked
        self._asked = None
        self.units = min(want, int(message["units"]))
        self.good_until = sent + int(min(hold_ms, int(message["hold_ms"])) * (1 - MARGIN))
        return True

    def catch_up(self, number: int) -> None:
        """The relay has seen later requests than this Mac remembers making."""

        self.number = max(self.number, number)

    def forget_everything(self, whole: int, steady_ms: int) -> None:
        """This Mac's memory is older than its deeds. Assume all was spent."""

        self.used = [[max(self.units, whole), steady_ms]]
        self.good_until = 0

    # -- keeping -----------------------------------------------------------

    def to_json(self, steady_ms: int) -> dict[str, Any]:
        """As ages and time left, which mean the same after a restart."""

        return {
            "units": self.units,
            "good_for": max(0, self.good_until - steady_ms),
            "used": [[units, max(0, steady_ms - at)] for units, at in self.used],
            "number": self.number,
        }

    def remember(self, kept: Mapping[str, Any], elapsed_ms: int | None, steady_ms: int) -> None:
        """Take back what was kept ``elapsed_ms`` ago.

        If nobody can tell how long ago that was, everything counts as spent
        just now and the share as run out: too strict, but never too generous.
        """

        ago = elapsed_ms or 0
        self.units = int(kept["units"])
        self.good_until = 0 if elapsed_ms is None else steady_ms + int(kept["good_for"]) - ago
        self.used = [
            [int(units), steady_ms if elapsed_ms is None else steady_ms - int(age) - ago]
            for units, age in kept["used"]
        ]
        self.number = int(kept["number"])

    # -- internals ---------------------------------------------------------

    def _note(self, units: int, steady_ms: int) -> None:
        self._forget_old(steady_ms)
        self.used.append([units, steady_ms])
        if len(self.used) > _MAX_USED:
            # Fold the oldest two together, at the later time: it counts longer.
            (first, _), (second, at) = self.used[0], self.used[1]
            self.used[:2] = [[first + second, at]]

    def _forget_old(self, steady_ms: int) -> None:
        self.used = [part for part in self.used if part[0] and part[1] > steady_ms - self.window_ms]


def two_purses(*, request_ceiling: int) -> dict[str, Purse]:
    """One for interruptions in any hour, one for money in any 24 hours.

    By a clock that is fast an hour is over too soon, and what was used in it would be
    free a moment early. So both windows are longer than they say, by more than any
    two clocks differ.
    """

    return {
        INTERRUPTIONS: Purse(INTERRUPTIONS, int(HOUR_MS * (1 + MARGIN))),
        MONEY: Purse(MONEY, int(DAY_MS * (1 + MARGIN)), step=request_ceiling),
    }


def elapsed(record: Mapping[str, Any], now: Instant, boot: str) -> int | None:
    """How long ago the purses were kept, or ``None`` if nobody can tell.

    The clock that counts sleep begins again when a Mac restarts. Then only the
    wall clock can say how long it was off, unless it was set back meanwhile.
    """

    if boot and record["boot"] == boot:
        return max(0, now.steady_ms - int(record["steady"]))
    off_for = now.wall_ms - int(record["wall"])
    return off_for if off_for >= 0 else None
