"""What one participant remembers about the work it was given.

A participant is whoever can change something: a browser profile, an editor
window, an agent's own process. It may crash at any moment, and the commands
that reach it may be late, repeated or out of order. The journal is the part
of it that survives, and its rules are the whole safety argument:

*   A change is written down before it is made, together with what is needed to
    take it back.
*   A command to take something back counts **even if it arrives first**. The
    journal keeps a ``VOID`` entry, and the late original is refused.
*   No entry may be forgotten while the permission it belongs to could still
    be presented again. Permission always has an end, so entries do too.
*   Time never runs backwards here. A clock that is set back must not revive a
    permission that already ran out.

This module does no input or output. Every change goes to ``keep`` first; if
``keep`` raises, the change did not happen and no answer is given.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Any

Inverse = Mapping[str, Any]


def _nothing() -> Inverse:
    return MappingProxyType({})


class Phase(StrEnum):
    """Where one step stands."""

    BEGUN = "begun"
    """Written down. The change may or may not have been made."""
    DONE = "done"
    """Made, and looked at afterwards."""
    FAILED = "failed"
    """Looked at afterwards: nothing was changed."""
    UNDONE = "undone"
    """Made, then taken back."""
    VOID = "void"
    """Taken back before it was ever begun."""
    LEFT = "left"
    """Not taken back, because somebody else has changed it since."""


CLOSED = frozenset({Phase.FAILED, Phase.UNDONE, Phase.VOID, Phase.LEFT})
"""Phases that ask nothing more of the participant."""

GONE = CLOSED - {Phase.LEFT}
"""Phases that leave nothing behind. Asked again after forgetting such a step,
a participant still answers "there is nothing to take back", and is still right.
A step that was left in place must not be forgotten before that is understood."""


@dataclass(frozen=True, slots=True)
class Entry:
    """One step, as the participant remembers it."""

    step: str
    grant: str
    digest: str
    phase: Phase
    hold_until: int
    """The permission's last millisecond. The entry must outlive it."""
    inverse: Inverse = field(default_factory=_nothing)
    proof: str | None = None
    """What the change looked like once made; compared again before undoing."""
    settled: bool = False
    """The coordinator has acknowledged the final word on this step."""


@dataclass(frozen=True, slots=True)
class Change:
    """One durable write. Apply all of it or none of it."""

    latest: int
    put: Entry | None = None
    drop: tuple[str, ...] = ()


class Refusal(StrEnum):
    """Why a command was not carried out."""

    EXPIRED = "expired"
    REPLAYED = "replayed"
    MISMATCH = "mismatch"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class Go:
    """Nothing stands in the way. Prepare the inverse, then ``begin``."""


@dataclass(frozen=True, slots=True)
class Again:
    """Already done under this very permission. Report it once more."""

    entry: Entry


@dataclass(frozen=True, slots=True)
class No:
    """Do not do it."""

    why: Refusal
    entry: Entry | None = None


@dataclass(frozen=True, slots=True)
class Reverse:
    """There is something to take back. Check it is still ours, then do so."""

    entry: Entry


@dataclass(frozen=True, slots=True)
class Nothing:
    """There is nothing to take back, now or later."""

    entry: Entry


class JournalError(ValueError):
    """The caller broke the order in which a step may proceed."""


Admission = Go | Again | No
Recall = Reverse | Nothing | No


def _ignore(_: Change) -> None:
    return None


class Journal:
    """The surviving memory of one participant."""

    __slots__ = ("_entries", "_keep", "_latest")

    def __init__(
        self,
        entries: Iterable[Entry] = (),
        *,
        latest: int = 0,
        keep: Callable[[Change], None] = _ignore,
    ) -> None:
        self._entries = {entry.step: entry for entry in entries}
        self._latest = latest
        self._keep = keep

    # -- reading -----------------------------------------------------------

    @property
    def latest(self) -> int:
        """The latest moment this journal has ever witnessed."""

        return self._latest

    def get(self, step: str) -> Entry | None:
        return self._entries.get(step)

    def __iter__(self) -> Iterator[Entry]:
        return iter(tuple(self._entries.values()))

    def __len__(self) -> int:
        return len(self._entries)

    # -- doing -------------------------------------------------------------

    def admit(self, step: str, grant: str, digest: str, expires_at: int, now: int) -> Admission:
        """Decide whether a command to do ``step`` may proceed."""

        entry = self._entries.get(step)
        if entry is not None:
            if entry.grant != grant or entry.digest != digest:
                return No(Refusal.MISMATCH, entry)
            if entry.phase is Phase.DONE:
                return Again(entry)
            if entry.phase is Phase.BEGUN:
                return No(Refusal.UNRESOLVED, entry)
            return No(Refusal.REPLAYED, entry)
        if max(now, self._latest) >= expires_at:
            return No(Refusal.EXPIRED)
        return Go()

    def begin(
        self, step: str, grant: str, digest: str, expires_at: int, inverse: Inverse, now: int
    ) -> Entry:
        """Write down that ``step`` is about to be made. Call before making it."""

        admission = self.admit(step, grant, digest, expires_at, now)
        if not isinstance(admission, Go):
            raise JournalError(f"step {step!r} may not begin")
        return self._put(
            Entry(step, grant, digest, Phase.BEGUN, expires_at, MappingProxyType(dict(inverse))),
            now,
        )

    def amend(self, step: str, inverse: Inverse, now: int) -> Entry:
        """Refine the inverse while the change is being made."""

        entry = self._expect(step, Phase.BEGUN)
        return self._put(replace(entry, inverse=MappingProxyType(dict(inverse))), now)

    def finish(self, step: str, proof: str | None, now: int) -> Entry:
        """The change was made, and this is what it looks like."""

        entry = self._expect(step, Phase.BEGUN)
        return self._put(replace(entry, phase=Phase.DONE, proof=proof), now)

    def fail(self, step: str, now: int) -> Entry:
        """Nothing was changed."""

        entry = self._expect(step, Phase.BEGUN)
        return self._put(replace(entry, phase=Phase.FAILED), now)

    # -- taking back -------------------------------------------------------

    def recall(self, step: str, grant: str, digest: str, expires_at: int, now: int) -> Recall:
        """Decide what a command to take ``step`` back asks for.

        ``expires_at`` is the end of the permission being taken back. When the
        original has not been seen, it is refused from here on.
        """

        entry = self._entries.get(step)
        if entry is None:
            return Nothing(self._put(Entry(step, grant, digest, Phase.VOID, expires_at), now))
        if entry.grant != grant or entry.digest != digest:
            return No(Refusal.MISMATCH, entry)
        if entry.phase in CLOSED:
            return Nothing(entry)
        return Reverse(entry)

    def undone(self, step: str, now: int) -> Entry:
        """The change was taken back, or was found never to have been made."""

        return self._close(step, Phase.UNDONE, now)

    def leave(self, step: str, now: int) -> Entry:
        """The change now belongs to somebody else. It stays."""

        return self._close(step, Phase.LEFT, now)

    # -- forgetting --------------------------------------------------------

    def settle(self, step: str, now: int) -> None:
        """The coordinator knows the final word. The entry may go in time."""

        entry = self._entries.get(step)
        if entry is not None and entry.phase in CLOSED and not entry.settled:
            self._put(replace(entry, settled=True), now)
        self.sweep(now)

    def release(self, step: str, now: int) -> None:
        """The change is kept for good, so it can no longer be taken back."""

        entry = self._entries.get(step)
        if entry is not None and entry.phase is Phase.DONE:
            self._put(replace(entry, phase=Phase.LEFT, settled=True), now)
        self.sweep(now)

    def sweep(self, now: int) -> tuple[str, ...]:
        """Forget steps whose permission can never be used again."""

        moment = max(now, self._latest)
        gone = tuple(
            entry.step
            for entry in self._entries.values()
            if moment >= entry.hold_until
            and (entry.phase in GONE or (entry.phase is Phase.LEFT and entry.settled))
        )
        if gone:
            self._keep(Change(latest=moment, drop=gone))
            self._latest = moment
            for step in gone:
                del self._entries[step]
        return gone

    # -- internals ---------------------------------------------------------

    def _expect(self, step: str, phase: Phase) -> Entry:
        entry = self._entries.get(step)
        if entry is None or entry.phase is not phase:
            found = "missing" if entry is None else entry.phase.value
            raise JournalError(f"step {step!r} is {found}, expected {phase.value}")
        return entry

    def _close(self, step: str, phase: Phase, now: int) -> Entry:
        entry = self._entries.get(step)
        if entry is None or entry.phase not in (Phase.BEGUN, Phase.DONE):
            found = "missing" if entry is None else entry.phase.value
            raise JournalError(f"step {step!r} is {found}, nothing to take back")
        return self._put(replace(entry, phase=phase), now)

    def _put(self, entry: Entry, now: int) -> Entry:
        moment = max(now, self._latest)
        self._keep(Change(latest=moment, put=entry))
        self._latest = moment
        self._entries[entry.step] = entry
        return entry
