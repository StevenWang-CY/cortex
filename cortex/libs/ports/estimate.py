"""How somebody is working at this moment, as far as Cortex can tell.

Whoever estimates it stands behind this port, and keeps what it needs for that itself.
Nobody who asks needs to know how it was found out, and everybody has to cope with not
knowing: that is the usual answer.
"""

from __future__ import annotations

from typing import Protocol


class Reading(Protocol):
    """What could be told at one moment. Both are about what happened, not about a mind."""

    @property
    def deep(self) -> bool:
        """They have been with one thing for a while, and are with it now."""

    @property
    def hard(self) -> bool:
        """It is hard going, and there is something to point at."""


class Estimate(Protocol):
    def now(self) -> Reading | None:
        """How it is now. ``None`` if nobody can tell."""


class NoEstimate:
    """Nobody estimates anything."""

    def now(self) -> Reading | None:
        return None


__all__ = ["Estimate", "NoEstimate", "Reading"]
