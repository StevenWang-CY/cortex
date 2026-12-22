"""What a :class:`~cortex.link.node.Node` answers: to keep, to send, and to tell."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from cortex.link.envelope import Keyring
from cortex.link.shared import Shared


@dataclass(frozen=True, slots=True)
class Instant:
    """Now, on both clocks: what the wall says, and time that counts sleep."""

    wall_ms: int
    steady_ms: int


@dataclass(frozen=True, slots=True)
class Changed:
    """Another Mac changed something that is shared."""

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
        "clock is wrong", "clocks disagree", "from the future", "unlinked", "needs update",
        "broken entry", "relay differs", "not let in",
    ]
    """``clock is wrong``: another Mac's. ``clocks disagree``: this Mac's and the
    relay's, and it takes no part until they agree. ``from the future``: they do
    again, but this Mac wrote something under a date that has not come. It has to
    be linked anew."""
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
