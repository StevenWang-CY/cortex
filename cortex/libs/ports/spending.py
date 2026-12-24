"""How often Cortex may speak, and how much it may spend.

Both limits belong to a person, not to a Mac. Whoever keeps them for one Mac or for
several stands behind this port, and nobody who asks needs to know which it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

MICROS = 1_000_000
"""Money is counted in millionths of a dollar."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """Whether Cortex may speak now, and in a word why not."""

    may: bool
    why: str = ""

    @property
    def refuses(self) -> bool:
        """It is a no that somebody has to hear of. ``not yet`` is none: whoever asks all the same gets
        it a moment later."""

        return not self.may and self.why != "not yet"


@dataclass(frozen=True, slots=True)
class Spent:
    """The money of the last 24 hours."""

    micros: int
    limit: int | None
    """``None``: there is no limit."""


class NotKept(Exception):
    """What would be used cannot be written down. So nothing was used, and nothing may be."""


class Spending(Protocol):
    """Takes from the limits. A yes is written down before it is given."""

    def may_speak(self) -> Verdict:
        """What :meth:`speak` would say. It takes nothing."""

    async def speak(self) -> Verdict:
        """Ask directly before something is shown, and show it only after a yes."""

    def fits(self, micros: int) -> Verdict:
        """What :meth:`reserve` would say. It takes nothing. ``enough``: so much is not left of the
        limit. ``out of touch``: this Mac has used up its share, and the others, who may have some
        left, cannot be reached. ``not yet``: they can be, and this Mac gets a share as soon as
        somebody is at it. :meth:`reserve` waits a moment for that."""

    async def reserve(self, micros: int) -> bool:
        """Set aside the most that a request can cost, before it is sent. ``False``: there is no
        room for it below the limit. Raises :class:`NotKept`."""

    async def settle(self, reserved: int, micros: int) -> None:
        """Replace what was set aside with what it has cost."""

    def spent(self) -> Spent: ...


__all__ = ["MICROS", "NotKept", "Spending", "Spent", "Verdict"]
