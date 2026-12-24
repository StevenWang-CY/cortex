"""What one participant remembers about the work it was given.

A participant is whoever can change something: a browser profile, an editor
window, an agent's own process. It may crash at any moment, and the commands
that reach it may be late, repeated or out of order. The journal is the part
of it that survives, and its rules are the whole safety argument:

*   A change is written down before it is made, together with what is needed to
    take it back.
*   What came of a step and the report about it are one durable write. A crash
    can keep a report from being sent, never from being repeated.
*   A command to take something back counts **even if there is nothing yet**. The
    journal keeps a ``VOID`` entry, and the late original is refused.
*   No entry goes before its permission has ended. A command that comes twice
    is recognised until then, and answered as it was before.
*   What stands has its entry for as long as anybody may want it back, and so has
    what was left in its place: whoever asks for that hears that it was left. That
    there was nothing to take back would not be true.
*   An entry that goes leaves its **place**: when its coordinator gave the
    command, on a clock of that coordinator's own that only moves forward. All
    that was said up to there is over. No wall clock is asked, so one that was
    wrong, or is set, neither revives what was forgotten nor shuts out what is
    new.

This module does no input or output. Every change goes to ``keep`` first; if
``keep`` raises, the change did not happen and no answer is given.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Any

Inverse = Mapping[str, Any]
"""What it takes to undo a step and to recognise what it changed. JSON values
only, because it has to survive in a file."""

COORDINATORS = 8
"""Of so many coordinators it is remembered how far they had come: of the one that
speaks, and of the latest others. Which of them speaks can change back, because
greetings travel like all other letters."""


def _nothing() -> Inverse:
    return MappingProxyType({})


class Phase(StrEnum):
    """Where one step stands."""

    BEGUN = "begun"
    """Written down. The change may or may not have been made."""
    DONE = "done"
    """Made, and looked at afterwards."""
    FAILED = "failed"
    """Refused, or looked at afterwards: nothing is there."""
    UNDONE = "undone"
    """Made, then taken back."""
    VOID = "void"
    """Taken back before it was ever begun."""
    LOST = "lost"
    """Taken back while part of the memory is missing. It may have been made,
    and nobody knows how to undo it."""
    LEFT = "left"
    """Not taken back: it belongs to somebody else now, or is kept for good."""


CLOSED = frozenset(Phase) - {Phase.BEGUN, Phase.DONE}
"""Phases that ask nothing more of the participant."""


@dataclass(frozen=True, slots=True)
class Place:
    """When a coordinator said something, among all that it says."""

    epoch: str
    """The coordinator process. Another one counts for itself."""
    at: int
    """The moment, on a clock of that process that only moves forward."""


@dataclass(frozen=True, slots=True)
class Permission:
    """One permission to do one step. The step belongs to it alone: what comes
    under another one is not done and not answered, as long as this one is known."""

    step: str
    grant: str
    digest: str
    """A fingerprint of exactly what may be done."""
    ends: int
    """From this moment on it is worth nothing."""


@dataclass(frozen=True, slots=True)
class Word:
    """One report about a step."""

    to: str
    """The command it answers."""
    number: int
    """Of two answers to one command, the higher number is the later word."""
    says: str
    """What it says, in one word. Two reports that say the same are no news."""
    body: Any
    """The exact message, so that repeating it repeats every letter."""


@dataclass(frozen=True, slots=True)
class Entry(Permission):
    """One step, as the participant remembers it. It outlives its permission."""

    phase: Phase
    place: Place
    """Where the command stands that began this entry."""
    inverse: Inverse = field(default_factory=_nothing)
    word: Word | None = None
    """The latest report about this step. It is repeated until it is heard."""
    said: int = 0
    """The number of the latest report. No two answers to a command share one."""
    heard: bool = False
    """The coordinator has the latest report."""
    until: int = 0
    """After this moment nobody asks for it back. Zero for what was never begun."""


@dataclass(frozen=True, slots=True)
class Change:
    """One durable write. Apply all of it or none of it."""

    epoch: str | None
    forgotten: int
    put: Entry | None = None
    drop: tuple[str, ...] = ()
    over: Place | None = None
    """What this coordinator had said up to that moment is over."""


@dataclass(frozen=True, slots=True)
class Kept:
    """Everything that survives, and all a participant starts from."""

    entries: tuple[Entry, ...] = ()
    forgotten: int = 0
    """No permission that ends before this moment counts. It is set when part of
    the memory is lost: what was lost may have been a refusal."""
    epoch: str | None = None
    """The coordinator process whose permissions are honoured."""
    damaged: bool = False
    """Part of the memory could not be read, so a step that is not in it may
    still have been made. This is kept like everything else: it stays true until
    nothing from before can stand any more, which only the surface can know."""
    over: tuple[Place, ...] = ()
    """What these coordinators had said up to that moment is over."""

    def after(self, change: Change) -> Kept:
        """What is kept once ``change`` is written."""

        entries = {entry.step: entry for entry in self.entries}
        places = [entries.pop(step).place for step in change.drop]
        if change.over is not None:
            places.append(change.over)
        if change.put is not None:
            entries[change.put.step] = change.put
        return replace(
            self,
            entries=tuple(entries.values()),
            forgotten=change.forgotten,
            epoch=change.epoch,
            over=_passed(self.over, places, change.epoch),
        )


def _passed(
    over: tuple[Place, ...], dropped: Iterable[Place], speaking: str | None
) -> tuple[Place, ...]:
    """What is over once these places are, the longest ago first."""

    latest = {place.epoch: place for place in over}
    for place in dropped:
        before = latest.pop(place.epoch, place)
        latest[place.epoch] = max(before, place, key=lambda one: one.at)
    if speaking in latest:
        # The one that matters most is the last to go.
        latest[speaking] = latest.pop(speaking)
    return tuple(latest.values())[-COORDINATORS:]


@dataclass(frozen=True, slots=True)
class Go:
    """Nobody here knows the step. Hand this to ``begin``, ``refuse`` or ``void``."""

    asked: Permission
    place: Place
    """Where the command stands that names it."""


class JournalError(ValueError):
    """The caller broke the order in which a step may proceed."""


def _ignore(_: Change) -> None:
    return None


class Journal:
    """The surviving memory of one participant."""

    __slots__ = ("_keep", "_kept")

    def __init__(self, kept: Kept = Kept(), *, keep: Callable[[Change], None] = _ignore) -> None:
        self._kept = kept
        self._keep = keep

    # -- reading -----------------------------------------------------------

    @property
    def epoch(self) -> str | None:
        """The coordinator process whose permissions are honoured."""

        return self._kept.epoch

    @property
    def damaged(self) -> bool:
        """Part of the memory is missing."""

        return self._kept.damaged

    def get(self, step: str) -> Entry | None:
        return next((entry for entry in self._kept.entries if entry.step == step), None)

    def unheard(self) -> tuple[Entry, ...]:
        """Steps whose latest report nobody has confirmed. This is the outbox."""

        return tuple(entry for entry in self if entry.word is not None and not entry.heard)

    def __iter__(self) -> Iterator[Entry]:
        return iter(self._kept.entries)

    def __len__(self) -> int:
        return len(self._kept.entries)

    # -- doing -------------------------------------------------------------

    def admit(self, asked: Permission, place: Place, *, now: int) -> Go | Entry | None:
        """Decide whether a command to do a step may proceed.

        An entry is the answer if this very permission was used before, and the
        latest report in it is what there is to say. ``None`` means that it must
        not be done, and that nothing can be said either: it is too late, or was
        given by somebody who does not speak here, or the step belongs to another
        permission. A step that is not known is either new, or so old that its
        entry was dropped. Its place tells which.
        """

        entry = self.get(asked.step)
        if entry is not None:
            return entry if _is_about(entry, asked) else None
        speaks = place.epoch == self.epoch
        ended = asked.ends <= max(now, self._kept.forgotten)
        return Go(asked, place) if speaks and not ended and not self._is_over(place) else None

    def miss(self, asked: Permission, place: Place, *, now: int) -> None:
        """``admit`` has turned a command away. If it was because its permission has ended, it
        is over for good: the clock may be set back, and the command come once more."""

        if self.get(asked.step) is None and asked.ends <= now and place.epoch == self.epoch:
            if not self._is_over(place):
                self._write(Change(self.epoch, self._kept.forgotten, over=place))

    def begin(self, go: Go, inverse: Inverse, until: int) -> Entry:
        """Write down that a step is about to be made. Call before making it. Nobody asks for
        it back after ``until``."""

        return self._put(replace(self._new(go, Phase.BEGUN), inverse=_frozen(inverse), until=until))

    def refuse(self, go: Go, word: Word | None) -> Entry:
        """Write down that a step will not be made."""

        return self._put(_told(self._new(go, Phase.FAILED), word))

    def amend(self, step: str, inverse: Inverse, word: Word | None = None) -> Entry:
        """More is known now about undoing a step that stands, or may stand."""

        entry = replace(self._expect(step, Phase.BEGUN, Phase.DONE), inverse=_frozen(inverse))
        return self._put(_told(entry, word))

    def finish(self, step: str, word: Word | None) -> Entry:
        """The change was made. Whoever looked at it says so in ``word``."""

        return self._put(_told(replace(self._expect(step, Phase.BEGUN), phase=Phase.DONE), word))

    # -- taking back -------------------------------------------------------

    def recall(self, asked: Permission, place: Place) -> Go | Entry | None:
        """Find what a command to take a step back is about.

        ``asked`` names the permission that is taken back, and ``place`` is where
        this command stands, which is later. Whoever gets a ``Go`` hands it to
        ``void``. ``None`` means that the step belongs to another permission.
        """

        entry = self.get(asked.step)
        if entry is None:
            return Go(asked, place)
        return entry if _is_about(entry, asked) else None

    def void(self, go: Go, word: Word | None) -> Entry:
        """Taken back before it was begun. If the original comes after all, it is refused."""

        phase = Phase.LOST if self.damaged else Phase.VOID
        return self._put(_told(self._new(go, phase), word))

    def fail(self, step: str, word: Word | None) -> Entry:
        """Nothing is there."""

        return self._close(step, Phase.FAILED, word, Phase.BEGUN)

    def undone(self, step: str, word: Word | None) -> Entry:
        """The change was taken back."""

        return self._close(step, Phase.UNDONE, word, Phase.BEGUN, Phase.DONE)

    def leave(self, step: str, word: Word | None) -> Entry:
        """The change now belongs to somebody else. It stays, and how to undo it is forgotten."""

        entry = self._expect(step, Phase.BEGUN, Phase.DONE)
        return self._put(_told(replace(entry, phase=Phase.LEFT, inverse=_nothing()), word))

    def release(self, step: str) -> None:
        """Whatever is there is kept for good, so it can no longer be taken back."""

        entry = self.get(step)
        if entry is not None and entry.phase not in CLOSED:
            self._put(replace(entry, phase=Phase.LEFT, inverse=_nothing(), heard=True))

    def let_go(self, step: str, until: int) -> None:
        """Nobody has said that it is kept, and nobody asks for it any more. Forget how to
        undo it. If somebody asks all the same, they hear until then that it was left."""

        entry = self._expect(step, Phase.BEGUN, Phase.DONE)
        self._put(replace(
            entry, phase=Phase.LEFT, until=until, inverse=_nothing(), word=None, heard=True,
        ))

    # -- reporting ---------------------------------------------------------

    def say(self, step: str, word: Word) -> Entry:
        """Replace the latest report. Where the step stands does not change."""

        return self._put(_told(self._expect(step, *Phase), word))

    def hear(self, step: str, number: int) -> None:
        """The coordinator has the report with this number.

        An answer to an earlier report says nothing about the latest one.
        """

        entry = self.get(step)
        if entry is not None and entry.said == number and not entry.heard:
            self._put(replace(entry, heard=True))

    # -- forgetting --------------------------------------------------------

    def sweep(self, now: int, spare: Collection[str] = ()) -> tuple[str, ...]:
        """Forget steps whose story and whose permission are over.

        Nobody has to have heard of the end. Where nothing is left, "there is
        nothing to take back" stays the right answer without the entry. What was left
        in place must be understood first, and then it is still known for as long as
        somebody may ask for it, without the words of its last report. Reports about
        the steps in ``spare`` have only just been sent, and get their time to arrive.
        """

        over = [
            entry
            for entry in self
            if now >= entry.ends
            and entry.phase in CLOSED
            and (entry.heard or entry.phase is not Phase.LEFT)
            and entry.step not in spare
        ]
        known = [entry for entry in over if entry.phase is Phase.LEFT and now < entry.until]
        for entry in known:
            if entry.word is not None:
                self._put(replace(entry, word=None))
        gone = tuple(entry.step for entry in over if entry not in known)
        if gone:
            self._write(Change(self.epoch, self._kept.forgotten, drop=gone))
        return gone

    def forget(self, which: Callable[[Entry], bool] = lambda entry: True) -> None:
        """Forget every step, whatever came of it, or only those of ``which`` this is true. What was
        said about them so far is over."""

        if steps := tuple(entry.step for entry in self if which(entry)):
            self._write(Change(self.epoch, self._kept.forgotten, drop=steps))

    def turn(self, epoch: str) -> None:
        """This coordinator speaks from now on, and only its permissions count.

        What was lost with part of the memory had been granted by the one before,
        so it no longer matters. But if nobody knows who that was, it may have been
        this one.
        """

        if epoch != self.epoch:
            self._write(Change(epoch, self._kept.forgotten if self.epoch is None else 0))

    # -- internals ---------------------------------------------------------

    def _is_over(self, place: Place) -> bool:
        return any(p.epoch == place.epoch and place.at <= p.at for p in self._kept.over)

    def _new(self, go: Go, phase: Phase) -> Entry:
        asked = go.asked
        if self.get(asked.step) is not None:
            raise JournalError(f"step {asked.step!r} is already known")
        return Entry(asked.step, asked.grant, asked.digest, asked.ends, phase, go.place)

    def _expect(self, step: str, *phases: Phase) -> Entry:
        entry = self.get(step)
        if entry is None or entry.phase not in phases:
            found = "missing" if entry is None else entry.phase.value
            raise JournalError(f"step {step!r} is {found}, expected {' or '.join(phases)}")
        return entry

    def _close(self, step: str, phase: Phase, word: Word | None, *before: Phase) -> Entry:
        return self._put(_told(replace(self._expect(step, *before), phase=phase), word))

    def _put(self, entry: Entry) -> Entry:
        self._write(Change(self.epoch, self._kept.forgotten, put=entry))
        return entry

    def _write(self, change: Change) -> None:
        self._keep(change)
        self._kept = self._kept.after(change)


def _is_about(entry: Entry, asked: Permission) -> bool:
    return (entry.grant, entry.digest) == (asked.grant, asked.digest)


def _told(entry: Entry, word: Word | None) -> Entry:
    return entry if word is None else replace(entry, word=word, said=word.number, heard=False)


def _frozen(inverse: Inverse) -> Inverse:
    return MappingProxyType(dict(inverse))
