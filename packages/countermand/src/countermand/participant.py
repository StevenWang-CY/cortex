"""Carries out commands to do and to undo, and survives dying at any line.

One command at a time, and for every step the same order: write down, act,
look, write down what was seen together with the report, send. Wherever the
process dies, the journal then knows what may have happened, and looking at the
world settles the rest.

A repeated or late command never causes a second report. It is answered with
the latest one, word for word, and that one is repeated until it is heard. A
command that does not count is not answered at all. Its coordinator has a
deadline of its own, and what is said here could contradict something that is
already forgotten.

``ts/src/participant.ts`` is this module in TypeScript. The stories in
``contracts/participant`` hold both to the same behaviour.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from countermand.journal import (
    CLOSED,
    Entry,
    Go,
    Inverse,
    Journal,
    Permission,
    Phase,
    Place,
    Word,
)

INVERSE_LIMIT = 16_384
"""How much may be remembered to undo one step, in bytes of JSON without spaces."""

FIRST_NUMBER = 1
"""Answers the command to do. A command to undo gets it only from somebody who
has lost their memory: that is a guess, and outranks nothing."""

LAST_NUMBER = 100
"""Belongs to the one answer that is always final: nothing is left of a step
that nobody here remembers. An empty memory cannot know which numbers were
used, so no other answer may ever have this one."""

SAME_MOMENT_MS = 10_000
"""What is approved together and fails together is put back together, within
this time. Later, whatever is in front of the person is theirs."""


def same_moment(since: int, now: int) -> bool:
    """Whether a change made at ``since`` still counts as happening now."""

    return 0 <= now - since < SAME_MOMENT_MS


WORD_HOLDS_MS = 600_000
"""So long the word of a person holds. What they ask back goes although it is in use. But an
undo may have to wait, for a process that is not running, and whoever comes back to a thing
hours later uses it for a reason."""


def word_holds(since: int, now: int) -> bool:
    """Whether what a person asked for at ``since`` still counts as their word. If the clock
    was set back in between, nobody can tell, and it does not."""

    return 0 <= now - since < WORD_HOLDS_MS


# -- commands -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Step(Permission):
    """One step to be made."""

    act: Any


@dataclass(frozen=True, slots=True)
class Do:
    """Make these changes."""

    place: Place
    """Who grants it, and when. What was granted later stands later."""
    revision: int
    """The consent it was granted under. The number grows when consent changes."""
    let_go_after: int
    """So many milliseconds after a permission has ended, whoever sends this does not ask for
    its change any more. The participant lets go of what is older."""
    steps: tuple[Step, ...]


@dataclass(frozen=True, slots=True)
class Undo:
    """Take these changes back."""

    id: str
    why: str
    asked: bool
    """The person asked for this. If nobody did, what they use now stays."""
    since: int
    """When it was asked for, by the clock on the wall. The word of a person holds for ten
    minutes. After that it is an undo like any other."""
    place: Place
    """Who wants them back, and since when. That is later than they were granted."""
    steps: tuple[Permission, ...]


# -- what an effect answers ---------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ready:
    """It can be done here, and this is what it takes to undo it."""

    inverse: Inverse


@dataclass(frozen=True, slots=True)
class Standing:
    """Something was made, finished or not, and this is what undoes it."""

    inverse: Inverse


@dataclass(frozen=True, slots=True)
class Absent:
    """Nothing is there."""


@dataclass(frozen=True, slots=True)
class Verified:
    """All is as it should be, and ``seen`` is what was looked at to know that."""

    detail: str
    """One sentence for the person."""
    seen: Any


@dataclass(frozen=True, slots=True)
class Failure:
    """It did not work out."""

    code: str
    """One word for programs."""
    detail: str


@dataclass(frozen=True, slots=True)
class Made(Verified):
    """The change was made."""


@dataclass(frozen=True, slots=True)
class Already(Verified):
    """It was so before. Nothing was changed, so there is nothing to undo."""


@dataclass(frozen=True, slots=True)
class Undone(Verified):
    """The change was taken back."""


@dataclass(frozen=True, slots=True)
class Gone(Verified):
    """It is gone already."""


@dataclass(frozen=True, slots=True)
class Nothing(Verified):
    """There is nothing to take back. It was never made, or nobody here remembers it."""


@dataclass(frozen=True, slots=True)
class Left(Verified):
    """It stays, because somebody else has changed it or is using it."""


@dataclass(frozen=True, slots=True)
class Refused(Failure):
    """It will not be done, and nothing was touched."""


@dataclass(frozen=True, slots=True)
class Unmade(Failure):
    """It was tried, and nothing is changed."""


@dataclass(frozen=True, slots=True)
class Unsure(Failure):
    """Nobody can tell whether something is changed."""


@dataclass(frozen=True, slots=True)
class Stuck(Failure):
    """It could not be taken back. It is worth trying again."""


Outcome = Made | Already | Undone | Gone | Nothing | Left | Refused | Unmade | Unsure | Stuck


class Effects(Protocol):
    """The only part that touches the world.

    An error that is raised counts as not knowing: whatever was being done may
    have happened.

    Everything else waits for the call at hand, so every call has to come to an
    end. What could hang needs a time limit of its own, and raises when that has
    passed. As long as the change could still be made after that, ``find`` must
    not say that nothing is there.
    """

    def prepare(self, act: Any) -> Ready | Already | Refused:
        """Look, do not touch: can it be done here, and what would undo it?"""

    def make(
        self, act: Any, inverse: Inverse, amend: Callable[[Inverse], None]
    ) -> Made | Unmade | Unsure:
        """Make the change. Call ``amend`` as soon as more is known about undoing
        it. That raises if it cannot be written down, or takes more than
        ``INVERSE_LIMIT``."""

    def find(self, inverse: Inverse) -> Standing | Absent | Unsure:
        """The process died while making it. Look, do not touch: what is there?"""

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        """Take it back, unless somebody else has changed it since.

        If nobody ``asked`` for it, or that is too long ago, being in use is reason enough to
        leave it.

        Looking and taking have to be one act where the other side allows it. A
        change that falls between the two is lost otherwise.
        """


# -- everything else around a participant -------------------------------------


@dataclass(frozen=True, slots=True)
class Moment:
    """Now, on two clocks."""

    wall: int
    """Milliseconds. It can be wrong, and it can jump."""
    mono: int
    """Nanoseconds that only move forward, to say how long something took."""


@dataclass(frozen=True, slots=True)
class Report:
    """What is to be said about one step, before it is worded for the wire."""

    to: str
    """The command it answers: the grant of a step, or the id of an undo."""
    why: str | None
    """The reason given for the undo. ``None`` when this answers a command to do."""
    step: Permission
    outcome: Outcome
    number: int
    """Of two answers to one command, the higher number is the later word."""
    since: Moment | None
    """When work on it began. ``None`` if there was none, because the answer
    follows from the command alone. It may be given again after everything about
    the step was forgotten, and must then read the same: no clock, no chance."""


class Host(Protocol):
    """What a participant needs from the program it lives in."""

    def clock(self) -> Moment: ...

    def gate(self, command: Do) -> Refused | None:
        """This participant's own reasons not to act: it is paused, may only
        suggest, or consent was withdrawn."""

    def word(self, report: Report) -> Any:
        """Write the message. It is kept, and repeated exactly like this."""

    def send(self, body: Any) -> None:
        """Pass a message on. It may get lost; it is repeated until it is heard."""

    def trouble(self, error: Exception) -> None:
        """Something could not be finished. This is for a log: nothing was
        promised, and the coordinator will ask again."""


class Participant:
    """Whoever can change something, at the far end of an unreliable wire."""

    def __init__(self, journal: Journal, effects: Effects, host: Host) -> None:
        self._journal = journal
        self._effects = effects
        self._host = host
        self._speaking = journal.epoch
        self._waiting: deque[Callable[[], None]] = deque()
        self._at_work = False

    # -- what the coordinator says -----------------------------------------

    def connected(self, epoch: str) -> None:
        """The coordinator can be reached, for the first time or again.

        Say so before anything it sends is handed on. What the one before it had
        granted is worth nothing from now on, so greetings must not overtake each
        other. On one connection at a time they do not.
        """

        self._speaking = epoch
        self._in_turn(self._catch_up)

    def do(self, command: Do) -> None:
        def work() -> None:
            self._listen()
            for step in command.steps:
                self._repeat(self._do(command, step))
            self._let_go(command.let_go_after)
            self._tidy(command.steps)

        self._in_turn(work)

    def undo(self, command: Undo) -> None:
        def work() -> None:
            for step in command.steps:
                self._repeat(self._undo(command, step))
            self._tidy(command.steps)

        self._in_turn(work)

    def heard(self, reports: Iterable[tuple[str, int]]) -> None:
        """The coordinator has these reports, each named by its step and the number it carried."""

        def work() -> None:
            for step, number in reports:
                self._journal.hear(step, number)
            self._tidy()

        self._in_turn(work)

    def release(self, steps: Iterable[str]) -> None:
        """Whatever these steps have changed is kept for good. The coordinator no
        longer offers to undo it."""

        def work() -> None:
            for step in steps:
                self._journal.release(step)
            self._tidy()

        self._in_turn(work)

    def learn(self, better: Callable[[Inverse], Inverse | None]) -> None:
        """More has become known about undoing what stands, for example where it is by now.

        ``better`` gets what is remembered of one change after the other, and gives back what
        is to be remembered instead, or ``None`` if that is the same as before.
        """

        def work() -> None:
            for entry in self._journal:
                inverse = None if entry.phase in CLOSED else better(entry.inverse)
                if inverse is not None and _fits(inverse):
                    self._journal.amend(entry.step, inverse)

        self._in_turn(work)

    def forget(self, which: Callable[[Entry], bool] = lambda entry: True) -> None:
        """Remember nothing of any step, or of those of ``which`` this is true. Whatever stands
        stays, and what was asked for until now is not done if it comes once more."""

        self._in_turn(lambda: self._journal.forget(which))

    # -- doing -------------------------------------------------------------

    def _do(self, command: Do, step: Step) -> Entry | None:
        """Make one step. Returns the entry whose report is due, if there is one."""

        since = self._host.clock()

        def report(outcome: Outcome) -> Word:
            return self._word(Report(step.grant, None, step, outcome, FIRST_NUMBER, since))

        admitted = self._journal.admit(step, command.place, now=since.wall)
        if admitted is None:
            self._journal.miss(step, command.place, now=since.wall)
            return None
        if isinstance(admitted, Entry):
            return self._settle(admitted) if _is_unsettled(admitted) else admitted
        ready = self._host.gate(command) or self._prepare(step.act)
        if not isinstance(ready, Ready):
            return self._journal.refuse(admitted, report(ready))
        # Looking may have taken a while. The permission has to last until now.
        by_now = self._host.clock().wall
        if self._journal.admit(step, command.place, now=by_now) is None:
            self._journal.miss(step, command.place, now=by_now)
            return None
        self._journal.begin(admitted, ready.inverse, step.ends + command.let_go_after)
        made = self._make(step, ready.inverse)
        if isinstance(made, Made):
            return self._journal.finish(step.step, report(made))
        if isinstance(made, Unmade):
            return self._journal.fail(step.step, report(made))
        return self._journal.say(step.step, report(made))

    def _prepare(self, act: Any) -> Ready | Already | Refused:
        try:
            ready = self._effects.prepare(act)
            if isinstance(ready, Ready) and not _fits(ready.inverse):
                return Refused("inverse_too_large", "Undoing this would take too much to remember")
            return ready
        except Exception as error:
            return Refused("cannot_prepare", _text(error))

    def _make(self, step: Step, inverse: Inverse) -> Made | Unmade | Unsure:
        def amend(better: Inverse) -> None:
            if not _fits(better):
                raise ValueError("undoing this would take too much to remember")
            self._journal.amend(step.step, better)

        try:
            return self._effects.make(step.act, inverse, amend)
        except Exception as error:
            return Unsure("interrupted", _text(error))

    # -- after a death -----------------------------------------------------

    def _catch_up(self) -> None:
        """Settle what a death left open, then repeat what nobody confirmed."""

        self._listen()
        for entry in self._journal:
            if _is_unsettled(entry):
                self._settle(entry)
        for entry in self._journal.unheard():
            self._repeat(entry)
        self._tidy()

    def _listen(self) -> None:
        """Honour whoever speaks now, also if writing that down failed before."""

        if self._speaking is not None:
            self._journal.turn(self._speaking)

    def _settle(self, entry: Entry) -> Entry:
        """The process died while making this. Look, and say so at once rather
        than when the coordinator's deadline has passed."""

        found = self._find(entry.inverse)

        def report(outcome: Outcome) -> Word:
            number, since = entry.said + 1, self._host.clock()
            return self._word(Report(entry.grant, None, entry, outcome, number, since))

        if isinstance(found, Absent):
            word = report(Unmade("interrupted", "It was interrupted, and nothing of it is there"))
            return self._journal.fail(entry.step, word)
        word = report(Unsure("interrupted", "Stopped while the change was being made"))
        if isinstance(found, Standing) and _fits(found.inverse):
            return self._journal.amend(entry.step, found.inverse, word)
        return self._journal.say(entry.step, word)

    def _find(self, inverse: Inverse) -> Standing | Absent | Unsure:
        try:
            return self._effects.find(inverse)
        except Exception as error:
            return Unsure("cannot_tell", _text(error))

    # -- undoing -----------------------------------------------------------

    def _undo(self, command: Undo, step: Permission) -> Entry | None:
        """Take one step back. Returns the entry whose report is due, if there is one."""

        since = self._host.clock()
        entry = self._journal.recall(step, command.place)
        if entry is None:
            return None
        if isinstance(entry, Go):
            return self._journal.void(entry, self._blank(command, step, self._journal.damaged))

        number = max(entry.said, FIRST_NUMBER) + 1

        def report(outcome: Outcome) -> Word:
            return self._word(Report(command.id, command.why, step, outcome, number, since))

        if entry.phase in CLOSED:
            if entry.word is not None and entry.word.to == command.id:
                return entry
            if entry.phase in (Phase.VOID, Phase.LOST):
                blank = self._blank(command, step, entry.phase is Phase.LOST)
                return self._journal.say(step.step, blank)
            if number >= LAST_NUMBER:
                return entry
            return self._journal.say(step.step, report(_closed(entry)))
        outcome = self._reverse(entry, command.asked and word_holds(command.since, since.wall))
        word = report(outcome)
        if isinstance(outcome, Stuck):
            # The same obstacle again is no news, and one number has to be left
            # for the end of the story.
            before = entry.word
            old_news = before is not None and (before.to, before.says) == (word.to, word.says)
            if old_news or number + 1 >= LAST_NUMBER:
                return entry
            return self._journal.say(step.step, word)
        if isinstance(outcome, Left):
            return self._journal.leave(step.step, word)
        if isinstance(outcome, Nothing):
            return self._journal.fail(step.step, word)
        return self._journal.undone(step.step, word)

    def _blank(self, command: Undo, step: Permission, lost: bool) -> Word:
        """Answer for a step this journal knows nothing about.

        It was never made, or it is closed and forgotten. Nothing is there in
        either case, and nothing ever will be, so this outranks every earlier
        report. If memory was ``lost``, that is no more than a guess, and outranks
        nothing.
        """

        outcome: Outcome = Nothing("There was nothing to take back", None)
        number = LAST_NUMBER
        if lost:
            outcome = Stuck("memory_lost", "Part of what was remembered here cannot be read")
            number = FIRST_NUMBER
        return self._word(Report(command.id, command.why, step, outcome, number, None))

    def _reverse(self, entry: Entry, asked: bool) -> Undone | Gone | Nothing | Left | Stuck:
        """Take back what this participant wrote down itself.

        Nothing in a command says how to undo anything.
        """

        inverse = entry.inverse
        if entry.phase is Phase.BEGUN:
            found = self._find(inverse)
            if isinstance(found, Absent):
                return Nothing("Nothing of it is there", None)
            if isinstance(found, Unsure):
                return Stuck(found.code, found.detail)
            inverse = found.inverse
            if _fits(inverse):
                # The next look may not find it again.
                self._journal.amend(entry.step, inverse)
        try:
            return self._effects.undo(inverse, asked)
        except Exception as error:
            return Stuck("interrupted", _text(error))

    # -- reporting ---------------------------------------------------------

    def _word(self, report: Report) -> Word:
        outcome = report.outcome
        says = type(outcome).__name__
        if isinstance(outcome, Failure):
            says = f"{says}: {outcome.code}"
        return Word(report.to, report.number, says, self._host.word(report))

    def _repeat(self, entry: Entry | None) -> None:
        """Send the latest report. If that fails, nothing else has to wait for it."""

        if entry is not None and entry.word is not None:
            try:
                self._host.send(entry.word.body)
            except Exception as error:
                self._host.trouble(error)

    def _let_go(self, after: int) -> None:
        """Stop looking after changes that nobody asks for any more.

        The coordinator says when a change is kept, but a journal must not grow for ever if
        it does not. Only doing makes it grow. Once the coordinator is back would be too
        early, because the undo that has waited for this participant comes next.
        """

        now = self._host.clock().wall
        for entry in self._journal:
            if entry.phase not in CLOSED and now - entry.ends > after:
                self._journal.let_go(entry.step, now + after)

    def _tidy(self, just_named: Iterable[Permission] = ()) -> None:
        """Forget what is over, but not what was said a moment ago."""

        self._journal.sweep(self._host.clock().wall, spare={step.step for step in just_named})

    # -- one at a time -----------------------------------------------------

    def _in_turn(self, work: Callable[[], None]) -> None:
        """Do this now, or as soon as what is being done now is written down.

        An effect or a connection may call back in the middle of a step. A turn
        that fails, for example because the disk is full, promised nothing.
        """

        self._waiting.append(work)
        if self._at_work:
            return
        self._at_work = True
        try:
            while self._waiting:
                try:
                    self._waiting.popleft()()
                except Exception as error:
                    self._host.trouble(error)
        finally:
            self._at_work = False


def _is_unsettled(entry: Entry) -> bool:
    """The process died over it, and nobody has looked yet what came of it. Once
    something was said about that, looking again is no news."""

    return entry.phase is Phase.BEGUN and entry.word is None


def _closed(entry: Entry) -> Gone | Nothing | Left:
    """Answer another command to undo a step whose story is over."""

    if entry.phase is Phase.LEFT:
        return Left("It was left as it is", None)
    if entry.phase is Phase.UNDONE:
        return Gone("It is gone already", None)
    return Nothing("Nothing of it is there", None)


def _text(error: Exception) -> str:
    """Some errors have no text, but all have a name."""

    return str(error) or type(error).__name__


def _fits(inverse: Inverse) -> bool:
    """Whether this is little enough to be remembered."""

    text = json.dumps(dict(inverse), ensure_ascii=False, separators=(",", ":"))
    # Half of a character has no bytes of its own. JSON writes it as an escape.
    return len(text.encode("utf-8", "backslashreplace")) <= INVERSE_LIMIT
