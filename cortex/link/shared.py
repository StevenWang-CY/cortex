"""What a person's Macs agree on.

:class:`Shared` is one value that merges with itself. Merging is commutative,
associative and idempotent, so it does not matter in which order news arrives,
or how often. A change is written as a small ``Shared`` holding only what is
new, which means there is exactly one rule for combining changes, checkpoints
and whole states.

Each part has the meaning its subject needs:

*   **Pauses** are added and lifted by name. Lifting cancels only the pauses
    that Mac has seen, so a pause made elsewhere at the same moment stands.
*   **Goals** and **limits** follow the latest writer, each one separately.
*   **Sessions** are added once and never change. Forgetting one wins over
    adding it, because forgetting is a request about privacy.
*   **Revocations** only ever move forward. Permissions are not in here at all:
    a permission never travels, a revocation always does.
*   **Stretches** record when the person was at which Mac. A stretch only grows.
*   **Marks** are the moments Cortex spoke. They say when, never why: a reason
    such as "strain" would give away a reading that must not leave its Mac.
*   **Cleared** is a moment. Everything that happened before it is forgotten,
    including what a Mac that is still offline has not told the others yet.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import Any, Generic, TypeVar

from cortex.link.stamps import Stamp

K = TypeVar("K")
V = TypeVar("V")
T = TypeVar("T")

HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS
HORIZON_MS = 30 * DAY_MS
"""How long a removal is remembered.

A Mac that has been away longer must not merge what it still holds, because
the others may have forgotten what they removed. It starts again from theirs.
"""

KEEP_MS = 92 * DAY_MS
"""How long days and sessions are kept: one season. It is the same on every
Mac, because what one Mac dropped early the next merge would only bring back."""

RECENT_GOALS = 50

INTERRUPTIONS = "interruptions"
"""The limit on how often Cortex may speak in any hour."""
MONEY = "money"
"""The limit on what it may spend in any 24 hours, in millionths of a dollar."""


def _empty() -> Mapping[Any, Any]:
    return MappingProxyType({})


def _merge(one: Mapping[K, V], other: Mapping[K, V], join: Callable[[V, V], V]) -> Mapping[K, V]:
    if not other:
        return one
    if not one:
        return other
    merged = dict(one)
    for key, value in other.items():
        merged[key] = join(merged[key], value) if key in merged else value
    return MappingProxyType(merged)


@dataclass(frozen=True, slots=True)
class Written(Generic[T]):
    """A value and the moment it was written. The later one stands."""

    value: T
    at: Stamp

    def join(self, other: Written[T]) -> Written[T]:
        return other if other.at > self.at else self


STRICTNESS = {"quiet": 0, "pause": 1, "day": 2}
"""``quiet``: no suggestions. ``pause``: no sensing either. ``day``: work is over."""


@dataclass(frozen=True, slots=True)
class Pause:
    """A request for quiet. Without ``until`` it lasts until it is lifted."""

    kind: str
    since: int
    until: int | None = None
    by: str = ""
    """The Mac it was made on, so that the others can say where it came from."""

    def covers(self, now: int) -> bool:
        return self.until is None or now < self.until


@dataclass(frozen=True, slots=True)
class Quiet:
    """What all pauses in force amount to: the strictest kind, the latest end."""

    kind: str
    until: int | None
    by: str
    since: int


@dataclass(frozen=True, slots=True)
class MacInfo:
    """What a person needs in order to tell their Macs apart."""

    name: str
    model: str = ""
    app: str = ""
    left: bool = False
    """It has said goodbye. Its name stays, for the days it was part of."""


def _same(one: T, other: T) -> T:
    """Join for values that never change once written.

    Should two versions ever exist, every Mac still has to pick the same one.
    """

    return one if one == other or repr(one) >= repr(other) else other


def _same_session(one: Mapping[str, Any], other: Mapping[str, Any]) -> Mapping[str, Any]:
    return one if one == other or repr(sorted(one.items())) >= repr(sorted(other.items())) else other


def goal_key(title: str) -> str:
    """What makes two titles the same goal: "Write thesis" is "write thesis"."""

    return " ".join(title.split()).casefold()


@dataclass(frozen=True, slots=True)
class Shared:
    """Everything the Macs share. Empty fields mean "nothing new"."""

    pauses: Mapping[str, Pause] = field(default_factory=_empty)
    lifted: Mapping[str, int] = field(default_factory=_empty)
    goal: Written[str | None] | None = None
    goals: Mapping[str, Written[str | None]] = field(default_factory=_empty)
    """By :func:`goal_key`; the title as it was typed, or ``None`` once removed."""
    sessions: Mapping[str, Mapping[str, Any]] = field(default_factory=_empty)
    forgotten: Mapping[str, int] = field(default_factory=_empty)
    stretches: Mapping[tuple[str, int], int] = field(default_factory=_empty)
    marks: Mapping[tuple[str, int], str] = field(default_factory=_empty)
    spent: Mapping[tuple[str, int], int] = field(default_factory=_empty)
    """What a Mac spent in one hour of the calendar, in millionths of a dollar.

    Hours are counted from the epoch, so Macs in different time zones agree on
    them, and any of them can add the hours up into its own days."""
    revoked: Mapping[str, Stamp] = field(default_factory=_empty)
    limits: Mapping[str, Written[int | None]] = field(default_factory=_empty)
    """By name. ``None`` means there is no limit."""
    macs: Mapping[str, Written[MacInfo]] = field(default_factory=_empty)
    cleared: int = 0

    # -- merging -----------------------------------------------------------

    def merge(self, other: Shared) -> Shared:
        return Shared(
            pauses=_merge(self.pauses, other.pauses, _same),
            lifted=_merge(self.lifted, other.lifted, min),
            goal=_join(self.goal, other.goal),
            goals=_merge(self.goals, other.goals, Written.join),
            sessions=_merge(self.sessions, other.sessions, _same_session),
            forgotten=_merge(self.forgotten, other.forgotten, min),
            stretches=_merge(self.stretches, other.stretches, max),
            marks=_merge(self.marks, other.marks, max),
            spent=_merge(self.spent, other.spent, max),
            revoked=_merge(self.revoked, other.revoked, max),
            limits=_merge(self.limits, other.limits, Written.join),
            macs=_merge(self.macs, other.macs, Written.join),
            cleared=max(self.cleared, other.cleared),
        )

    def __bool__(self) -> bool:
        return any(bool(getattr(self, part.name)) for part in fields(self))

    # -- reading -----------------------------------------------------------

    def pauses_in_force(self, now: int) -> dict[str, Pause]:
        return {
            name: pause
            for name, pause in self.pauses.items()
            if name not in self.lifted and pause.covers(now)
        }

    def quiet(self, now: int) -> Quiet | None:
        """What the pauses in force add up to, or ``None``."""

        pauses = list(self.pauses_in_force(now).values())
        if not pauses:
            return None
        strictest = max(pauses, key=lambda p: (STRICTNESS.get(p.kind, 0), p.since, p.by))
        ends = [pause.until for pause in pauses]
        until = None if None in ends else max(end for end in ends if end is not None)
        return Quiet(strictest.kind, until, strictest.by, strictest.since)

    def recent_goals(self) -> list[str]:
        """Titles, the latest first."""

        kept = [
            (written.at, written.value)
            for written in self.goals.values()
            if written.value is not None and written.at.wall_ms >= self.cleared
        ]
        return [title for _, title in sorted(kept, reverse=True)[:RECENT_GOALS]]

    def visible_sessions(self) -> dict[str, Mapping[str, Any]]:
        return {
            name: session
            for name, session in self.sessions.items()
            if name not in self.forgotten and _ended(session) >= self.cleared
        }

    def spent_since(self, wall_ms: int) -> int:
        """What all Macs together spent since then, to the hour."""

        first = max(wall_ms, self.cleared) // HOUR_MS
        return sum(micros for (_, hour), micros in self.spent.items() if hour >= first)

    # -- forgetting --------------------------------------------------------

    def prune(self, now: int) -> Shared:
        """Drop what nobody can need any more.

        Depends only on times inside the state, so every Mac drops the same.
        """

        horizon = now - HORIZON_MS
        since = max(now - KEEP_MS, self.cleared)
        ended = {
            name
            for name, pause in self.pauses.items()
            if (pause.until is not None and pause.until < horizon)
            or self.lifted.get(name, now) < horizon
        }
        old = {name for name, session in self.sessions.items() if _ended(session) < since}
        recent = {goal_key(title) for title in self.recent_goals()}
        return Shared(
            pauses=_without(self.pauses, ended),
            lifted=_kept(self.lifted, lambda name, at: at >= horizon and name not in ended),
            goal=self.goal,
            goals=_kept(
                self.goals,
                lambda key, w: key in recent or (w.value is None and w.at.wall_ms >= horizon),
            ),
            sessions=_without(self.sessions, old),
            forgotten=_kept(self.forgotten, lambda _, at: at >= horizon),
            stretches=_kept(self.stretches, lambda _, end: end >= since),
            marks=_kept(self.marks, lambda key, _: key[1] >= since),
            spent=_kept(self.spent, lambda key, _: (key[1] + 1) * HOUR_MS > since),
            revoked=self.revoked,
            limits=self.limits,
            macs=self.macs,
            cleared=self.cleared,
        )


def _ended(session: Mapping[str, Any]) -> int:
    ended = session.get("ended_at", 0)
    return ended if isinstance(ended, int) else 0


def _join(one: Written[T] | None, other: Written[T] | None) -> Written[T] | None:
    if one is None or other is None:
        return one or other
    return one.join(other)


def _kept(values: Mapping[K, V], keep: Callable[[K, V], Any]) -> Mapping[K, V]:
    return MappingProxyType({key: value for key, value in values.items() if keep(key, value)})


def _without(values: Mapping[K, V], names: Iterable[K]) -> Mapping[K, V]:
    gone = set(names)
    return _kept(values, lambda key, _: key not in gone) if gone else values
