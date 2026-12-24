"""What a person's Macs agree on.

:class:`Shared` is one value that merges with itself. Merging is commutative,
associative and idempotent, so it does not matter in which order news arrives,
or how often. A change is written as a small ``Shared`` holding only what is
new, which means there is exactly one rule for combining changes, checkpoints
and whole states.

Each part has the meaning its subject needs:

*   **Pauses** are added and lifted by name. Lifting cancels only the pauses
    that Mac has seen, so a pause made elsewhere at the same moment stands.
*   The **goal**, **limits** and the names of **Macs** follow the latest writer,
    each one separately. That a Mac has **left** is not part of its name, or
    somebody who renames it at the same moment would call it back.
*   The quiet hours of the **week** follow the latest writer as a whole.
    Whoever draws over them sees all of them, and a week put together from two
    would be one that nobody has drawn.
*   **Sessions** are added once and never change, and neither do the **goals**
    of before. Each time that somebody named one stands by itself, so that one
    can be forgotten without the other.
*   **Withdrawals** of consent have names, like pauses, and stay for good.
    Permissions are not in here at all: a permission never travels, a
    withdrawal always does.
*   **Stretches** record when the person was at which Mac. A stretch only grows.
*   **Marks** are the moments Cortex spoke. They say when, never why: a reason
    such as "strain" would give away a reading that must not leave its Mac.
*   **Forgotten** are stretches of time, a day for example. Whatever began in
    one is gone, and what went on beyond it begins with its end. That wins over
    telling it, however late somebody tells it who was away, because forgetting
    is a request about privacy. And it is erased here and now, not merely hidden.
*   **Cleared** is a moment, one for each Mac that asked. The time before the
    latest of them is forgotten in the same way.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Set
from dataclasses import dataclass, field, fields, replace
from types import MappingProxyType
from typing import Any, Generic, TypeVar

from cortex.link.stamps import Stamp

K = TypeVar("K")
V = TypeVar("V")
T = TypeVar("T")

HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS
HORIZON_MS = 30 * DAY_MS
"""How long a pause is remembered that is over. See :meth:`Shared.prune`."""

KEEP_MS = 92 * DAY_MS
"""How long days, sessions and goals are kept: one season. It is the same on every
Mac, because what one Mac dropped early the next merge would only bring back."""

OWN_DAYS_MS = 181 * DAY_MS
"""A Mac keeps its own days for longer than it tells of them, which is 180 days. One
that comes back after months still has to hear that a day was to be forgotten."""

INTERRUPTIONS = "interruptions"
"""The limit on how often Cortex may speak in any hour."""
MONEY = "money"
"""The limit on what it may spend in any 24 hours, in millionths of a dollar."""


Week = Mapping[str, tuple[tuple[int, int], ...]]
"""For a day of the week, from which hour to which: ``{"monday": ((9, 11), (18, 24))}``."""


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

    def beginning(self, now: int) -> Pause:
        """As long a pause, beginning at another time."""

        until = None if self.until is None else now + max(0, self.until - self.since)
        return replace(self, since=now, until=until)


@dataclass(frozen=True, slots=True)
class Quiet:
    """What all pauses in force amount to: the strictest kind, the latest end."""

    kind: str
    until: int | None
    by: str
    since: int

    @classmethod
    def of(cls, pauses: Iterable[Pause]) -> Quiet | None:
        pauses = list(pauses)
        if not pauses:
            return None
        strictest = max(pauses, key=lambda p: (STRICTNESS.get(p.kind, 0), p.since, p.by))
        ends = [pause.until for pause in pauses]
        until = None if None in ends else max(end for end in ends if end is not None)
        return cls(strictest.kind, until, strictest.by, strictest.since)

    @property
    def is_a_pause(self) -> bool:
        """Nothing is measured either, so no Mac knows whether somebody is at it."""

        return self.kind != "quiet"


@dataclass(frozen=True, slots=True)
class MacInfo:
    """What a person needs in order to tell their Macs apart."""

    name: str
    model: str = ""
    app: str = ""


def _same(one: T, other: T) -> T:
    """Join for values that never change once written.

    Should two versions ever exist, every Mac still has to pick the same one.
    """

    return one if one == other or repr(one) >= repr(other) else other


def _same_session(one: Mapping[str, Any], other: Mapping[str, Any]) -> Mapping[str, Any]:
    if one == other:
        return one
    return max(one, other, key=lambda session: (_ended(session), repr(sorted(session.items()))))


def goal_key(title: str) -> str:
    """What makes two titles the same goal: "Write thesis" is "write thesis"."""

    return " ".join(title.split()).casefold()


@dataclass(frozen=True, slots=True)
class Shared:
    """Everything the Macs share. Empty fields mean "nothing new"."""

    pauses: Mapping[str, Pause] = field(default_factory=_empty)
    lifted: Mapping[str, int] = field(default_factory=_empty)
    goal: Written[str | None] | None = None
    goals: Mapping[tuple[str, int], str] = field(default_factory=_empty)
    """By :func:`goal_key` and when somebody named it; the title as it was typed."""
    week: Written[Week] | None = None
    """The hours of every week in which Cortex says nothing by itself."""
    sessions: Mapping[str, Mapping[str, Any]] = field(default_factory=_empty)
    forgotten: Mapping[tuple[int, int], int] = field(default_factory=_empty)
    """From when, until when, and when the person asked for it, by the clock of the relay. If that was
    before the end, it was a day that went on."""
    stretches: Mapping[tuple[str, int], int] = field(default_factory=_empty)
    marks: Mapping[tuple[str, int], str] = field(default_factory=_empty)
    spent: Mapping[tuple[str, int], int] = field(default_factory=_empty)
    """What a Mac spent in one hour of the calendar, in millionths of a dollar.

    Hours are counted from the epoch, so Macs in different time zones agree on
    them, and any of them can add the hours up into its own days."""
    revoked: Mapping[tuple[str, str], int] = field(default_factory=_empty)
    """Withdrawals of consent: what for, under a name of its own, and when.

    A permission is local and remembers the withdrawals it knew of. Should there
    be another, it is void. No clock is involved, so a Mac whose clock is slow
    cannot have its withdrawal overlooked."""
    limits: Mapping[str, Written[int | None]] = field(default_factory=_empty)
    """By name. ``None`` means there is no limit."""
    macs: Mapping[str, Written[MacInfo]] = field(default_factory=_empty)
    left: Mapping[str, int] = field(default_factory=_empty)
    """Macs that said goodbye. Their names stay, for the days they were part of."""
    cleared: Mapping[str, int] = field(default_factory=_empty)

    # -- merging -----------------------------------------------------------

    def merge(self, other: Shared) -> Shared:
        forgotten = _merge(self.forgotten, other.forgotten, min)
        cleared = _merge(self.cleared, other.cleared, max)
        notes = Shared(forgotten=forgotten, cleared=cleared)
        mine = self.heeding(notes) if other.forgets else self
        theirs = other.heeding(notes) if self.forgets else other
        return Shared(
            pauses=_merge(self.pauses, other.pauses, _same),
            lifted=_merge(self.lifted, other.lifted, min),
            goal=_join(mine.goal, theirs.goal),
            goals=_merge(mine.goals, theirs.goals, _same),
            week=_join(self.week, other.week),
            sessions=_merge(mine.sessions, theirs.sessions, _same_session),
            forgotten=forgotten,
            stretches=_merge(mine.stretches, theirs.stretches, max),
            marks=_merge(mine.marks, theirs.marks, max),
            spent=_merge(mine.spent, theirs.spent, max),
            revoked=_merge(self.revoked, other.revoked, min),
            limits=_merge(self.limits, other.limits, Written.join),
            macs=_merge(self.macs, other.macs, Written.join),
            left=_merge(self.left, other.left, min),
            cleared=cleared,
        )

    @property
    def forgets(self) -> bool:
        """Whether this asks for something to be forgotten."""

        return bool(self.forgotten or self.cleared)

    def heeding(self, notes: Shared) -> Shared:
        """Without what ``notes`` want forgotten.

        What would only be hidden comes back as soon as the note about
        forgetting it is dropped.
        """

        begins, since = notes._what_is_left(), max(notes.cleared.values(), default=0)
        goal, stretches, sessions = self.goal, dict[tuple[str, int], int](), dict[str, Any]()
        if goal is not None and begins(goal.at.wall_ms) != goal.at.wall_ms:
            # When it was named has to stay known. Another Mac may hear of an older goal only
            # after this, and would take that for the latest.
            goal = Written(None, goal.at) if goal.at.wall_ms >= since else None
        for (mac, start), end in self.stretches.items():
            if (at := begins(start)) == start or at < end:
                stretches[mac, at] = max(end, stretches.get((mac, at), 0))
        for name, session in self.sessions.items():
            if (at := begins(start := _began(session))) == start:
                sessions[name] = session
            elif at < _ended(session):
                sessions[name] = MappingProxyType({**session, "started_at": at})
        return replace(
            self,
            goal=goal, stretches=MappingProxyType(stretches), sessions=MappingProxyType(sessions),
            goals=_kept(self.goals, lambda key, _: begins(key[1]) == key[1]),
            marks=_kept(self.marks, lambda key, _: begins(key[1]) == key[1]),
            # Of a stretch it stays, because a limit counts on it. It says how much, and not for what.
            spent=_kept(self.spent, lambda key, _: (key[1] + 1) * HOUR_MS > since),
        )  # fmt: skip

    def __bool__(self) -> bool:
        return any(bool(getattr(self, part.name)) for part in fields(self))

    # -- reading -----------------------------------------------------------

    def standing(self) -> dict[str, Pause]:
        """The pauses that nobody lifted, whether or not their time is over."""

        return {name: pause for name, pause in self.pauses.items() if name not in self.lifted}

    def after_what_is_forgotten(self, at: int) -> int:
        """The first moment from then on that is not forgotten.

        Whatever happens now is to stay. But a clock that is some minutes behind may show a time that
        was forgotten a moment ago on another Mac, so it gets this one instead.
        """

        return self._what_is_left()(at)

    def _what_is_left(self) -> Callable[[int], int]:
        """Where something begins that began then, once all of this is forgotten."""

        since, stretches = max(self.cleared.values(), default=0), sorted(self.forgotten)

        def begins(at: int) -> int:
            at = max(at, since)
            for first, until in stretches:
                if first <= at < until:
                    at = until
            return at

        return begins

    def withdrawals(self, scope: str) -> Set[str]:
        """What a permission for ``scope`` must have known of to be valid."""

        return frozenset(name for about, name in self.revoked if about == scope)

    def latest_record(self) -> int:
        """When the latest thing happened that a person could want forgotten."""

        return max(
            [
                0,
                *(_ended(session) for session in self.sessions.values()),
                *self.stretches.values(),
                *(at for _, at in self.marks),
                *(at for _, at in self.goals),
                self.goal.at.wall_ms if self.goal else 0,
            ]
        )

    def spent_since(self, wall_ms: int) -> int:
        """What all Macs together spent since then, to the hour."""

        first = wall_ms // HOUR_MS
        return sum(micros for (_, hour), micros in self.spent.items() if hour >= first)

    # -- forgetting --------------------------------------------------------

    def prune(self, now: int) -> Shared:
        """Drop what nobody can need any more.

        It depends only on times inside the state, so every Mac drops the same.
        A note that a pause was lifted may go once the pause has come and gone.
        Whoever lifted it had read it, so that is the case as soon as this Mac has
        read all that anybody has read, and not before. A stretch that is forgotten
        may hold something that nobody has told yet. So it stays known for as long
        as any Mac could have kept that.
        """

        horizon, since = now - HORIZON_MS, now - KEEP_MS
        ended = {
            name
            for name, pause in self.pauses.items()
            if (pause.until is not None and pause.until < horizon)
            or self.lifted.get(name, now) < horizon
        }
        return replace(
            self,
            pauses=_kept(self.pauses, lambda name, _: name not in ended),
            lifted=_kept(self.lifted, lambda name, at: at >= horizon and name not in ended),
            goals=_kept(self.goals, lambda key, _: key[1] >= since),
            sessions=_kept(self.sessions, lambda _, session: _ended(session) >= since),
            forgotten=_kept(self.forgotten, lambda key, _: key[1] >= now - OWN_DAYS_MS),
            stretches=_kept(self.stretches, lambda _, end: end >= since),
            marks=_kept(self.marks, lambda key, _: key[1] >= since),
            spent=_kept(self.spent, lambda key, _: (key[1] + 1) * HOUR_MS > since),
        )

    # -- before anybody else has seen it -----------------------------------

    def without(self, change: Shared) -> Shared:
        """Take back a change, wherever it still stands."""

        def rest(part: str) -> Any:
            mine, gone = getattr(self, part), getattr(change, part)
            if part in _REGISTERS:
                return None if mine == gone else mine
            return _kept(mine, lambda key, value: key not in gone or gone[key] != value)

        return Shared(**{part.name: rest(part.name) for part in fields(self)})

    def urgent(self) -> tuple[Shared, Shared]:
        """What the person asked for just now and must not wait, and the rest.

        None of it depends on what time it is, except for when a pause ends.
        """

        now = Shared(
            pauses=self.pauses, lifted=self.lifted, revoked=self.revoked, left=self.left
        )
        return now, self.without(now)

    def postponed(self, by: int) -> Shared:
        """The same, with pauses that end later. This Mac's clock is behind by so much."""

        later = {name: pause.beginning(pause.since + by) for name, pause in self.pauses.items()}
        return replace(self, pauses=later)

    def halves(self) -> tuple[Shared, Shared]:
        """Two changes that together mean the same."""

        def split(part: str, half: slice) -> Any:
            return dict(list(getattr(self, part).items())[half])

        def middle(part: str) -> int:
            return (len(getattr(self, part)) + 1) // 2

        first = {part: split(part, slice(None, middle(part))) for part in _MAPS}
        second = {part: split(part, slice(middle(part), None)) for part in _MAPS}
        return Shared(goal=self.goal, week=self.week, **first), Shared(**second)

    def stamps(self) -> set[Stamp]:
        registers: list[Written[Any] | None] = [
            self.goal, self.week, *self.limits.values(), *self.macs.values()
        ]
        return {written.at for written in registers if written is not None}

    def latest_date(self) -> int:
        """The latest time that something in here claims to have happened."""

        return max(
            [
                0,
                *(at.wall_ms for at in self.stamps()),
                *(pause.since for pause in self.pauses.values()),
                *(_ended(session) for session in self.sessions.values()),
                *self.stretches.values(),
                *(at for _, at in self.marks), *(at for _, at in self.goals),
                *(until for _, until in self.forgotten),
                *(hour * HOUR_MS for _, hour in self.spent),
                *self.lifted.values(), *self.forgotten.values(), *self.revoked.values(),
                *self.left.values(), *self.cleared.values(),
            ]
        )

    def redated(self, now: int, latest: int, limit: int, stamp: Callable[[], Stamp]) -> Shared:
        """Put right whatever bears a date after ``limit``, which has not come yet.

        What the person asked for begins now, and a pause lasts as long as it was
        meant to. What is to be forgotten goes up to ``latest``, which is now by
        whichever clock is ahead. When something else really happened nobody can
        say any more, so it is left out.
        """

        again = {at: stamp() for at in sorted(self.stamps()) if at.wall_ms > limit}

        def anew(written: Written[T]) -> Written[T]:
            return Written(written.value, again.get(written.at, written.at))

        def from_now(pause: Pause) -> Pause:
            return pause.beginning(now) if pause.since > limit else pause

        def by_now(at: int) -> int:
            return now if at > limit else at

        def so_far(until: int) -> int:
            return latest if until > limit else until

        return Shared(
            pauses={name: from_now(pause) for name, pause in self.pauses.items()},
            lifted={name: by_now(at) for name, at in self.lifted.items()},
            goal=None if self.goal is None else anew(self.goal),
            goals={(key, by_now(at)): title for (key, at), title in self.goals.items()},
            week=None if self.week is None else anew(self.week),
            sessions=_kept(self.sessions, lambda _, session: _ended(session) <= limit),
            forgotten={
                (first, so_far(until)): by_now(at)
                for (first, until), at in self.forgotten.items() if first < so_far(until)
            },
            stretches={k: by_now(end) for k, end in self.stretches.items() if k[1] <= limit},
            marks=_kept(self.marks, lambda key, _: key[1] <= limit),
            spent=_kept(self.spent, lambda key, _: key[1] * HOUR_MS <= limit),
            revoked={key: by_now(at) for key, at in self.revoked.items()},
            limits={name: anew(units) for name, units in self.limits.items()},
            macs={mac: anew(info) for mac, info in self.macs.items()},
            left={mac: by_now(at) for mac, at in self.left.items()},
            cleared={mac: so_far(at) for mac, at in self.cleared.items()},
        )


_REGISTERS = ("goal", "week")
"""One value each. Every other part is a map."""
_MAPS = tuple(part.name for part in fields(Shared) if part.name not in _REGISTERS)


def _ended(session: Mapping[str, Any]) -> int:
    ended = session.get("ended_at", 0)
    return ended if isinstance(ended, int) else 0


def _began(session: Mapping[str, Any]) -> int:
    began = session.get("started_at")
    return began if isinstance(began, int) else _ended(session)


def _join(one: Written[T] | None, other: Written[T] | None) -> Written[T] | None:
    if one is None or other is None:
        return one or other
    return one.join(other)


def _kept(values: Mapping[K, V], keep: Callable[[K, V], Any]) -> Mapping[K, V]:
    return MappingProxyType({key: value for key, value in values.items() if keep(key, value)})
