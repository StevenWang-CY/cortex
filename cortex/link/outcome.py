"""What a :class:`~cortex.link.node.Node` answers: to keep, to send, and to tell."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from cortex.link.envelope import Keyring
from cortex.link.shared import Shared
from cortex.link.stamps import Instant


@dataclass(frozen=True, slots=True)
class Changed:
    """Something shared changed, and this Mac did not know.

    ``by`` is another Mac, or this one, if it went back to a backup and now reads
    what it wrote after that.
    """

    by: str
    change: Shared


@dataclass(frozen=True, slots=True)
class LeftOff:
    """Where the person left off on another Mac. ``None``: nothing to offer."""

    mac: str
    at_ms: int
    workspace: Mapping[str, Any] | None


@dataclass(frozen=True, slots=True)
class FloorMoved:
    """Another Mac speaks now, or this one does, or nobody."""

    holder: str | None


@dataclass(frozen=True, slots=True)
class Presence:
    """Which Macs are connected, and when the others last were."""

    here: frozenset[str]
    seen_ms: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class Belonging:
    """A Mac was let in or shut out. These belong now."""

    macs: frozenset[str]


@dataclass(frozen=True, slots=True)
class Left:
    """This Mac's goodbye is with the relay. It may forget the link and its keys."""


@dataclass(frozen=True, slots=True)
class Trouble:
    """Something only a person can put right."""

    what: Literal[
        "clocks disagree", "unlinked", "needs update", "broken entry", "relay differs",
        "kept back", "not let in",
    ]
    """``clocks disagree``: this Mac's and the relay's. What it writes waits until
    they agree. ``relay differs``: it tells two Macs two different histories.
    ``kept back``: another Mac has read more of this one's log than the relay
    hands over here."""
    mac: str
    detail: str = ""


News = Changed | LeftOff | FloorMoved | Presence | Belonging | Left | Trouble


@dataclass(slots=True)
class Outcome:
    """Keep ``keys``, then ``keep``, all of it or none. Then ``send``. Then tell ``news``.

    Then ``hang_up``, if it says so, and dial again after a while.
    """

    keys: Keyring | None = None
    """New shared keys. They go to the Keychain, before anything else is kept."""
    keep: dict[str, Any] = field(default_factory=dict)
    """Records to write, by key. ``None`` removes one."""
    send: list[dict[str, Any]] = field(default_factory=list)
    news: list[News] = field(default_factory=list)
    hang_up: bool = False

    def then(self, other: Outcome) -> Outcome:
        self.keys = other.keys or self.keys
        self.keep.update(other.keep)
        self.send.extend(other.send)
        self.news.extend(other.news)
        self.hang_up = self.hang_up or other.hang_up
        return self


__all__ = [
    "Belonging", "Changed", "FloorMoved", "Instant", "Left", "LeftOff", "News", "Outcome",
    "Presence", "Trouble",
]
