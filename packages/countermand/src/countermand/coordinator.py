"""What a coordinator decides, as pure functions.

A coordinator offers changes, grants permission for them, hands the steps to
participants and hears what came of it: late, twice, in any order, or never.
Everything it may conclude from that is in here. Nothing in this module reads a
clock, keeps a record or sends a message, so the same decisions run in a
daemon, in a simulator and in a test. Whoever calls writes the result down
before acting on it.

*   An offer is agreed to once, as a whole, or not at all. If one of its steps
    fails, what was made of the others is taken back.
*   A report proves what somebody looked at, and no more.
*   A proven undo outweighs every report that the change was made, however late
    that one arrives. A step is made at most once, so nothing brought it back.
*   What was made although the approval had ended has to go. Only what is kept
    stays, whatever turns up.
*   Time takes nothing back. It ends the offer to undo, and the change is kept.
*   An undo is said again until somebody answers. Nobody is waited for for ever.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from countermand.participant import Moment

# -- the life of an offer -----------------------------------------------------


class State(StrEnum):
    """Where an offer to change something stands."""

    PROPOSED = "proposed"
    """Written down. Nobody has seen it."""
    DELIVERED = "delivered"
    """Somebody can see it."""
    APPLYING = "applying"
    """Somebody agreed to it, and its steps are with the participants."""
    APPLIED = "applied"
    """All of it is there, and can still be taken back."""
    FAILED = "failed"
    """Nothing of it is there."""
    RESTORING = "restoring"
    """It is being taken back."""
    RESTORE_FAILED = "restore_failed"
    """Not all of it could be taken back. It is worth trying again."""
    RESTORED = "restored"
    """Nothing of it is left to take back."""
    KEPT = "kept"
    """The time to take it back is over. What is there stays."""
    ABANDONED = "abandoned"
    """Closed before anybody agreed to it."""


TRANSITIONS: Mapping[State, frozenset[State]] = MappingProxyType(
    {
        State.PROPOSED: frozenset({State.DELIVERED, State.ABANDONED}),
        State.DELIVERED: frozenset({State.APPLYING, State.ABANDONED}),
        State.APPLYING: frozenset({State.APPLIED, State.FAILED, State.RESTORING}),
        State.APPLIED: frozenset({State.KEPT, State.RESTORING}),
        State.RESTORING: frozenset({State.RESTORED, State.RESTORE_FAILED}),
        State.RESTORE_FAILED: frozenset({State.RESTORING, State.RESTORED}),
        # Only for something that turns up although somebody had said that it is not there.
        State.FAILED: frozenset({State.RESTORING}),
        State.RESTORED: frozenset({State.RESTORING}),
        State.KEPT: frozenset(),
        State.ABANDONED: frozenset(),
    }
)
"""Every move there is."""

CLOSED = frozenset({State.FAILED, State.RESTORED, State.KEPT, State.ABANDONED})
"""States that ask nothing more of anybody, as long as what was reported is true."""


class IllegalMove(ValueError):
    """There is no way from one state to the other."""


def check(current: str, target: str) -> None:
    """Raise unless an offer may move from ``current`` to ``target``."""

    if target not in TRANSITIONS[State(current)]:
        raise IllegalMove(f"an offer that is {current} cannot become {target}")


# -- what somebody wants of it ------------------------------------------------


class Why(StrEnum):
    """Why something has to become of an offer. If there are several reasons, the first in
    this order counts."""

    ASKED = "asked"
    """A person wants it back."""
    WITHDRAWN = "withdrawn"
    """The consent for it is gone."""
    PUT_AWAY = "put_away"
    """A person wants to see no more of it."""
    STOPPING = "stopping"
    """The coordinator ends, or begins again after it ended."""
    OVER = "timed_out"
    """It has been in its state for as long as that may last."""


class Act(StrEnum):
    """What is to be done about it."""

    LEAVE = "leave"
    """Nothing."""
    ABANDON = "abandon"
    """Close it. Nothing was ever done."""
    KEEP = "keep"
    """Close it. What is there stays."""
    UNDO = "undo"
    """Take back what is there, or may be, with a command of its own."""
    GIVE_UP = "give_up"
    """Stop waiting for whoever was asked to take it back."""


_ACTS: Mapping[State, Mapping[Why, Act]] = {
    State.PROPOSED: dict.fromkeys(Why, Act.ABANDON),
    State.DELIVERED: dict.fromkeys(Why, Act.ABANDON),
    State.APPLYING: {
        # Whoever puts the card away has still agreed to what it said.
        Why.ASKED: Act.UNDO,
        Why.WITHDRAWN: Act.UNDO,
        Why.STOPPING: Act.UNDO,
        Why.OVER: Act.UNDO,
    },
    State.APPLIED: {
        Why.ASKED: Act.UNDO,
        Why.WITHDRAWN: Act.UNDO,
        Why.PUT_AWAY: Act.KEEP,
        Why.OVER: Act.KEEP,
    },
    State.RESTORING: {Why.ASKED: Act.UNDO, Why.OVER: Act.GIVE_UP},
    State.RESTORE_FAILED: {Why.ASKED: Act.UNDO},
}


def settle(state: str, why: Why) -> Act:
    """Decide what becomes of an offer.

    A change that everybody saw through is touched for two reasons only: a person
    asks, or the consent for it is gone. An approval that nobody can see through any
    more has failed as a whole.

    As long as something is there, every time a person asks is an undo of its own. It
    says when they asked, and that it was they who did, which counts even against a
    thing in use. And a participant that finds the same obstacle again repeats its last
    word, so only a new undo gets a new answer.
    """

    return _ACTS.get(State(state), {}).get(why, Act.LEAVE)


# -- what reports prove -------------------------------------------------------


class Proof(StrEnum):
    """What one report proves about its step."""

    MADE = "made"
    """The change was made, and somebody looked."""
    ALREADY = "already"
    """It was so before. Nothing was changed."""
    UNSURE = "unsure"
    """Something may be there. Nobody can tell."""
    FAILED = "failed"
    """It did not work out, and nobody says that something is left."""
    GONE = "gone"
    """Nothing of it is left to take back."""
    STUCK = "stuck"
    """It could not be taken back."""


def weigh(
    *, undo: bool, worked: bool, looked: bool, nothing: bool = False, perhaps: bool = False
) -> Proof:
    """Say what a report proves.

    ``undo`` tells which command it answers, one to do or one to take back.
    ``worked`` is what it claims and ``looked`` whether somebody checked. About
    the change itself it may say that ``nothing`` was changed, or that
    ``perhaps`` something was. A report that is in doubt about itself is
    believed in that, whatever else it claims.
    """

    seen = worked and looked
    if undo:
        return Proof.GONE if seen else Proof.STUCK
    if perhaps:
        return Proof.UNSURE
    if not seen:
        return Proof.FAILED
    return Proof.ALREADY if nothing else Proof.MADE


@dataclass(frozen=True, slots=True)
class Evidence:
    """One report about one step."""

    step: str
    to: str
    """The command it answers: a permission, or an undo."""
    number: int
    """Its place among the answers to that command. The order in which reports
    arrive says nothing."""
    proof: Proof


def _none() -> Mapping[str, Evidence]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class Balance:
    """What all reports together say is there right now."""

    made: Mapping[str, Evidence] = field(default_factory=_none)
    """Steps that stand, with the report each of them rests on."""
    unsure: Mapping[str, Evidence] = field(default_factory=_none)
    """Steps that may stand."""

    @property
    def standing(self) -> frozenset[str]:
        return frozenset(self.made) | frozenset(self.unsure)


def balance(history: Iterable[Evidence]) -> Balance:
    """Add up everything that was ever reported."""

    reports = tuple(history)
    gone = _gone(reports)
    latest = _latest(
        report
        for report in reports
        if report.proof in (Proof.MADE, Proof.UNSURE) and report.step not in gone
    )
    return Balance(
        {step: report for step, report in latest.items() if report.proof is Proof.MADE},
        {step: report for step, report in latest.items() if report.proof is Proof.UNSURE},
    )


def may_stand(history: Iterable[Evidence], handed_out: Collection[str]) -> frozenset[str]:
    """What has to be taken back so that nothing is left.

    That is every step that was made or may have been, and every one that was handed
    out and never reported. Whoever has said that nothing was changed need not take
    anything back, and a step handed to nobody was never made.
    """

    reports = tuple(history)
    heard = {report.step for report in reports if report.proof is not Proof.STUCK}
    return balance(reports).standing | (frozenset(handed_out) - heard)


def conclude(
    state: str, history: Iterable[Evidence], *, to: str, steps: Collection[str]
) -> State | None:
    """Say what the reports come to. ``None``: nothing yet that would move the offer.

    ``to`` is the command that was given last, and ``steps`` is what it is about: the
    permission, or the undo that is under way. After an approval that failed or was
    taken back there is none. A step that is gone needs no answer any more, whichever
    command the report about it was for.
    """

    reports, now = tuple(history), State(state)
    standing = balance(reports).standing
    answers = _latest(report for report in reports if report.to == to)
    if now is State.APPLYING:
        if set(steps) - answers.keys():
            return None
        if {answer.proof for answer in answers.values()} <= {Proof.MADE, Proof.ALREADY}:
            return State.APPLIED
        return State.RESTORING if standing else State.FAILED
    if now not in (State.RESTORING, State.RESTORE_FAILED, State.FAILED, State.RESTORED):
        return None
    if standing - set(steps):
        # Nobody was asked for this. It was made although the approval had ended.
        return State.RESTORING
    if not steps:
        return None
    left = set(steps) - _gone(reports)
    if not left:
        return State.RESTORED
    return None if left - answers.keys() else State.RESTORE_FAILED


def _gone(reports: Iterable[Evidence]) -> frozenset[str]:
    return frozenset(report.step for report in reports if report.proof is Proof.GONE)


def _latest(reports: Iterable[Evidence]) -> dict[str, Evidence]:
    """The report with the highest number about each step."""

    latest: dict[str, Evidence] = {}
    for report in reports:
        before = latest.get(report.step)
        if before is None or report.number >= before.number:
            latest[report.step] = report
    return latest


# -- time ---------------------------------------------------------------------

_DAY_MS = 86_400_000

LONGEST_WAIT_MS = 7 * _DAY_MS
"""So long somebody who was asked to take something back is waited for. They may never
come back, and what they made may still be there. That has to be said at some point. If
they do come back, their answer counts."""

LONGEST_STORY_MS = 28 * _DAY_MS
"""So long after it was first asked back an offer is forgotten, however often somebody has
tried since. So nobody is ever asked about a change that is older."""

LET_GO_AFTER_MS = 30 * _DAY_MS
"""A participant forgets how to take a change back once the coordinator says that it is
kept, or so long after its permission has ended, which is later than anybody asks. Whoever
is asked all the same says that the change was left as it is, and never that there was
nothing to take back."""

LONGEST_UNDO_MS = LET_GO_AFTER_MS - LONGEST_STORY_MS
"""So long a change may be offered to be undone at most. Whoever asks for it in the last
moment, and tries again and again, is through before a participant lets go."""


def time_left(*, ends: int, lasts: int, since: Moment | None, now: Moment) -> int:
    """How much is left of something that ``lasts`` so many milliseconds.

    The wall clock can be set, and the other one starts anew with every
    process. Whichever leaves less is believed. ``since`` is ``None`` for what
    began before this process did; then only the wall clock can tell, and it may
    not say more than the whole.
    """

    by_wall = ends - now.wall
    if since is None:
        return min(by_wall, lasts)
    return min(by_wall, lasts - max(0, now.mono - since.mono) // 1_000_000)


def forgettable(
    offers: Iterable[tuple[str, str, int, int | None]], *, keep_ms: int, at_most: int
) -> frozenset[str]:
    """Which offers need not be remembered any longer.

    ``offers`` names each with its state, and says how many milliseconds ago it changed
    last and somebody wanted it back for the first time, if anybody did. Those that are
    closed may go when they are old, and the oldest of them as soon as there are too many.
    An undo that failed may go only when it is old, because until then it is worth trying
    again. What has never been asked back ends by itself within minutes.
    """

    by_age = sorted((-changed, name, state, asked) for name, state, changed, asked in offers)
    old = {
        name
        for changed, name, state, asked in by_age
        if (-changed > keep_ms and (state in CLOSED or state == State.RESTORE_FAILED))
        or (asked is not None and asked > LONGEST_STORY_MS)
    }
    rest = [name for _, name, state, _ in by_age if state in CLOSED and name not in old]
    return frozenset(old) | frozenset(rest[: max(0, len(rest) - at_most)])


# -- saying it again ----------------------------------------------------------

FIRST_PAUSE_MS = 30_000
LONGEST_PAUSE_MS = 600_000
AFTER_AN_ANSWER_MS = 120_000
"""So long after an undo was asked for, somebody who has answered that a step did not work
is asked for it again. The obstacle may have been a passing one. Later, whatever stands
there is the person's until they ask once more."""


def still_asked(
    steps: Collection[str], history: Iterable[Evidence], *, to: str, left: int
) -> frozenset[str]:
    """Which of these steps somebody still has to be asked to take back.

    ``to`` names the undo, and ``left`` is what is left of ``AFTER_AN_ANSWER_MS``. They are
    asked for each step until they say something about it. What is gone nobody asks for.
    """

    reports = tuple(history)
    answered = {report.step for report in reports if report.to == to} if left <= 0 else set()
    return frozenset(steps) - _gone(reports) - answered


@dataclass(frozen=True, slots=True)
class Told:
    """How often somebody was told something since they connected."""

    times: int
    at: int
    """When they were told last, in milliseconds on a clock that nobody can set."""

    def again(self, now: int) -> Told:
        return Told(self.times + 1, now)


def to_say(
    undos: Iterable[str], news: Iterable[str], *, told: Mapping[str, Told], now: int
) -> frozenset[str]:
    """What has to be said to somebody now.

    An undo may have got lost, or they had it and could not write it down. So one that
    they still have to be asked for is said again after half a minute, then after one,
    two and four, and in the end every ten minutes. ``news`` needs no answer and is said
    once. ``told`` begins anew with every connection: whoever comes back has missed what
    was said meanwhile.
    """

    due = {
        undo
        for undo in undos
        if undo not in told or now - told[undo].at >= _pause_after(told[undo].times)
    }
    return frozenset(due) | (frozenset(news) - told.keys())


def _pause_after(times: int) -> int:
    return min(FIRST_PAUSE_MS << min(times - 1, 10), LONGEST_PAUSE_MS)
