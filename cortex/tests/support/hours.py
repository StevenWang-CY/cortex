"""Which hour it is where a test runs. It holds for this process and for all that it starts."""

from __future__ import annotations

import os
import time

EVERYWHERE = "UTC"


def the_same_everywhere() -> None:
    """Every test begins with this. Else a moment that it names is another hour on each Mac."""

    _is_in(EVERYWHERE)


def make_it_noon() -> None:
    """For a test that begins at the real time, because a relay does, and lets some hours go by.

    A day of Cortex begins at four in the morning. Shortly before that the goal of such a test was one
    of yesterday before it was over.
    """

    ahead = 12 - time.gmtime().tm_hour
    _is_in(f"Etc/GMT{-ahead:+d}")  # In these names the sign is the other way round.


def _is_in(zone: str) -> None:
    os.environ["TZ"] = zone
    time.tzset()


__all__ = ["EVERYWHERE", "make_it_noon", "the_same_everywhere"]
