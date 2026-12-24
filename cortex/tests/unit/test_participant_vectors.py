"""The stories in ``contracts/participant``, played by the Python participant.

The browser and the editor run a translation of it in TypeScript, and play the
same files. ``contracts/participant/README.md`` explains the moves.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest
from countermand import journal, participant
from countermand.journal import CLOSED, Change, Kept, Permission, Phase
from countermand.lab import Crash, Tape, World
from countermand.participant import (
    Do,
    Gone,
    Moment,
    Nothing,
    Participant,
    Ready,
    Refused,
    Report,
    Stuck,
)

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention_transaction import (
    ActionReceipt,
    InterventionApplyCommand,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
)
from cortex.scripts import generate_participant_vectors as vectors
from cortex.scripts.participant_stories import AGAIN, DAY_MS
from cortex.tests.simulation import interventions
from cortex.tests.simulation.interventions import Surface
from cortex.tests.simulation.test_interventions_hold import IN_A_SURFACE
from cortex.tests.simulation.wire import (
    LONGEST_PERMISSION_MS,
    batch_of,
    state_frame,
    word_receipt,
)

DOCUMENTS = {
    surface.executor: json.loads(
        (vectors.CONTRACTS / f"{surface.executor}.json").read_text(encoding="utf-8")
    )
    for surface in vectors.SURFACES
}

MOMENTS = {
    ("before", "begin"): ("before writing", "begun"),
    ("after", "begin"): ("after writing", "begun"),
    ("after", "make"): ("act-1", "made, not written down"),
    ("before", "finish"): ("before writing", "done"),
    ("after", "finish"): ("after writing", "done"),
    ("after", "undo"): ("act-1", "taken back, not written down"),
    ("before", "close"): ("before writing", " undone"),
    ("after", "close"): ("after writing", " undone"),
}
"""How the points of a story are called where a surface may die, from its first
to its last word."""


class Stage(World):
    """A world in which the process dies exactly where a story says so."""

    def __init__(self) -> None:
        super().__init__(Tape())
        self.fatal: tuple[str, str] | None = None
        self.sent: list[dict[str, Any]] = []

    def may_crash(self, who: str, where: str) -> None:
        if self.fatal and where.startswith(self.fatal[0]) and where.endswith(self.fatal[1]):
            self.fatal = None
            raise Crash(where)

    def send(self, source: str, target: str, body: Any, label: str = "") -> None:
        batch: InterventionReceiptBatch = body[1]
        self.sent += [receipt.model_dump(mode="json") for receipt in batch.receipts]


class Player(Surface):
    """One surface, told a story move by move."""

    def __init__(self, document: Mapping[str, Any]) -> None:
        self.document = document
        self.stage = Stage()
        self.time = FakeClock(wall_unix_ms=document["wall"], mono_ns=vectors.MONO)
        self.allowed = True
        self.consent = 0
        self.seen = 0
        self.known: dict[str, dict[str, Any]] = {}
        super().__init__(
            document["surface"], document["instance"], document["surface"], self.stage, self.time
        )
        self.connect("A")

    def gate(self, command: Do) -> Refused | None:
        if not self.allowed:
            return Refused("execution_mode_denied", "Only suggestions are allowed here")
        if command.revision < self.consent:
            return Refused("consent_withdrawn", "Consent changed after this was approved")
        return None

    # -- the moves

    def play(self, move: Mapping[str, Any]) -> None:
        ((verb, what),) = move.items()
        moves: dict[str, Callable[[Any], None]] = {
            "deliver": self.deliver,
            "connect": self.connect,
            "restart": self.restart,
            "die": self.die,
            "wait": self.wait,
            "allow": lambda yes: setattr(self, "allowed", yes),
            "consent": lambda revision: setattr(self, "consent", revision),
            "obstacles": lambda count: setattr(self, "obstacles", count),
            "damage": self.damage,
            "person": self.person,
            "confirm": self.confirm,
            "expect": self.expect,
        }
        moves[verb](what)

    def deliver(self, name: str) -> None:
        frame = self.document["frames"][name]
        kind, payload = frame["type"], frame["payload"]
        try:
            if kind == "INTERVENTION_APPLY":
                self.receive("do", InterventionApplyCommand.model_validate(payload))
            elif kind == "INTERVENTION_RESTORE":
                self.receive("undo", InterventionRestoreCommand.model_validate(payload))
            else:
                self.receive("forget" if kind == "FORGET_EVERYTHING" else "state", payload)
        except (ValueError, Crash):
            pass

    def connect(self, coordinator: str) -> None:
        self.participant.connected(self.document["coordinators"][coordinator])

    def restart(self, coordinator: str) -> None:
        self.wake()
        self.connect(coordinator)

    def die(self, at: Mapping[str, str]) -> None:
        ((when, point),) = at.items()
        self.stage.fatal = MOMENTS[when, point]

    def wait(self, milliseconds: int) -> None:
        self.time.jump_wall(milliseconds)

    def damage(self, _: bool) -> None:
        self.kept = Kept(forgotten=self.time.unix_ms() + LONGEST_PERMISSION_MS, damaged=True)

    def person(self, act: str) -> None:
        if act == "closes it":
            self.screen.clear()
        for thing in self.screen:
            thing.read = True
            thing.changed = thing.changed or act == "makes it their own"

    def confirm(self, which: str) -> None:
        told = list({receipt["receipt_id"]: receipt for receipt in self.stage.sent}.values())
        receipt = {"latest": told[-1], "earlier": told[-2:][0]}.get(which)
        if receipt is None:
            receipt = {
                **told[-1],
                "receipt_id": "rcpt_other",
                "authorization_id": "grant-other",
                "action_id": "other",
                "idempotency_key": f"grant-other:other:{told[-1]['phase']}:1",
                "attempt": 1,
            }
        self.receive("state", state_frame(batch_of(receipt), "applied"))

    def expect(self, wanted: Mapping[str, Any]) -> None:
        fresh, self.seen = self.stage.sent[self.seen :], len(self.stage.sent)
        assert len(fresh) == len(wanted["says"]), [(r["phase"], r["status"]) for r in fresh]
        for receipt, line in zip(fresh, wanted["says"], strict=True):
            self._compare(receipt, line)
        assert (len(self.screen), sum(self.made.values())) == (wanted["standing"], wanted["made"])
        phases = {entry.step: entry.phase.value for entry in self.kept.entries}
        assert phases.items() >= wanted.get("journal", {}).items(), phases
        assert len(phases) == wanted.get("entries", len(phases)), phases
        assert not self.troubles and not self.taken_from_the_person

    def _compare(self, receipt: dict[str, Any], line: Mapping[str, Any]) -> None:
        ActionReceipt.model_validate(receipt)
        key = receipt["idempotency_key"]
        if line == AGAIN:
            assert receipt == self.known.get(key), "a new report where the old one was due"
            return
        assert key not in self.known, "an old report where a new one was due"
        self.known[key] = receipt
        said = {**receipt, "inverse": json.loads(receipt["inverse_payload_json"])}
        assert {name: said[name] for name in line} == line


STORIES = [
    pytest.param(name, story, id=f"{name}: {story['name']}")
    for name, document in DOCUMENTS.items()
    for story in document["stories"]
]


def _tell(surface: str, story: Mapping[str, Any]) -> None:
    player = Player(DOCUMENTS[surface])
    for move in story["moves"]:
        player.play(move)


@pytest.mark.parametrize(("surface", "story"), STORIES)
def test_the_reference_tells_the_story(surface: str, story: Mapping[str, Any]) -> None:
    _tell(surface, story)


def test_the_files_are_what_the_schema_writes_today() -> None:
    assert vectors.main(["--check"]) == 0


@pytest.mark.parametrize("text", DOCUMENTS["browser"]["texts"], ids=lambda text: ascii(text["said"][-30:]))
def test_the_daemon_takes_what_a_receipt_makes_of_a_text(text: Mapping[str, str]) -> None:
    step = Permission("iv-1:act-1", "grant-1", "0" * 64, vectors.WALL)
    report = Report("undo-1", "user_undo", step, Stuck("busy", text["said"]), 2, Moment(5, 5))
    receipt = word_receipt(report, boot_id=vectors.COORDINATORS["A"], now=Moment(5, 5), receipt_id="r")
    # As it arrives: as text, and not as an object of this process.
    sent = json.dumps({**batch_of(receipt).model_dump(mode="json"), "receipts": [receipt]})
    [arrived] = InterventionReceiptBatch.model_validate_json(sent).receipts
    assert arrived.verification_detail == arrived.error_message == text["written"]


# -- mistakes, planted one at a time ------------------------------------------


def _an_empty_memory_counts_from_one() -> Any:
    """Answer for a forgotten step as if it were the first report about it."""

    def blank(self: Participant, command: Any, step: Any, lost: bool) -> Any:
        outcome, since = Nothing("There was nothing to take back", None), self._host.clock()
        return self._word(Report(command.id, command.why, step, outcome, 1, since))

    return patch.object(Participant, "_blank", blank)


def _what_is_forgotten_leaves_no_trace() -> Any:
    """Its permission has ended, so nothing can come of it any more."""

    return patch.object(journal, "_passed", lambda over, dropped, speaking: over)


def _an_undo_is_booked_to_whoever_speaks() -> Any:
    """Who else should have asked for it?"""

    real = journal.Journal.recall

    def recall(self: journal.Journal, asked: Any, place: Any) -> Any:
        return real(self, asked, replace(place, epoch=self.epoch or place.epoch))

    return patch.object(journal.Journal, "recall", recall)


def _a_step_belongs_to_nobody() -> Any:
    """It has the right name, so it must be the one that is known."""

    return patch.object(journal, "_is_about", lambda entry, asked: True)


def _whatever_was_heard_can_go() -> Any:
    """The coordinator knows it now, so there is no need to know it here."""

    real = journal.Journal.sweep

    def sweep(self: journal.Journal, now: int, spare: Any = ()) -> Any:
        for entry in self:
            if entry.phase is Phase.DONE and entry.heard and now >= entry.ends:
                self._write(Change(self.epoch, 0, drop=(entry.step,)))
        return real(self, now, spare)

    return patch.object(journal.Journal, "sweep", sweep)


def _tidied_up_only_after_an_answer() -> Any:
    """Every answer is an occasion to look what can go, and there is no other."""

    real = Participant._tidy

    def tidy(self: Participant, just_named: Any = ()) -> None:
        if not just_named:
            real(self)

    return patch.object(Participant, "_tidy", tidy)


def _what_was_never_made_is_taken_back() -> Any:
    """There is nothing any more, whatever there was."""

    return patch.object(
        participant, "_closed", lambda entry: Gone("It is gone already", None)
    )


def _what_has_not_come_yet_is_not_over() -> Any:
    """It is less than ten minutes, so the word holds."""

    return patch.object(
        participant, "word_holds", lambda since, now: now - since < participant.WORD_HOLDS_MS
    )


def _nothing_is_let_go_of() -> Any:
    """The coordinator will say when something is kept."""

    return patch.object(Participant, "_let_go", lambda self, after: None)


def _let_go_of_after_a_week() -> Any:
    """Who asks for something back after that?"""

    real = Participant._let_go
    return patch.object(Participant, "_let_go", lambda self, after: real(self, 8 * DAY_MS))


def _what_is_let_go_of_is_forgotten() -> Any:
    """Nobody asks for it any more, so nobody has to know that it was made."""

    def let_go(self: Participant, after: int) -> None:
        now = self._host.clock().wall
        old = [e.step for e in self._journal if e.phase not in CLOSED and now - e.ends > after]
        self._journal._write(Change(self._journal.epoch, 0, drop=tuple(old)))

    return patch.object(Participant, "_let_go", let_go)


def _what_was_left_is_forgotten_once_that_is_heard() -> Any:
    """Everybody knows how it ended, so nothing has to be known of it."""

    real = journal.Journal.sweep

    def sweep(self: journal.Journal, now: int, spare: Any = ()) -> Any:
        left = [e.step for e in self if e.phase is Phase.LEFT and e.heard and now >= e.ends]
        if left:
            self._write(Change(self.epoch, 0, drop=tuple(left)))
        return real(self, now, spare)

    return patch.object(journal.Journal, "sweep", sweep)


def _what_came_too_late_may_come_again() -> Any:
    """Nothing was done, so nothing has to be remembered."""

    return patch.object(journal.Journal, "miss", lambda self, asked, place, *, now: None)


def _forgetting_begins_from_nothing() -> Any:
    """Everything was to be forgotten, so everything is."""

    def forget(self: journal.Journal) -> None:
        self._write(Change(self.epoch, 0, drop=tuple(entry.step for entry in self)))
        self._kept = replace(self._kept, over=())

    return patch.object(journal.Journal, "forget", forget)


def _an_approval_counts_for_its_window() -> Any:
    """Somebody has pressed a button in another window, so it is for that one."""

    real = interventions.read_do

    def read_do(command: InterventionApplyCommand, executor: str) -> Do:
        grant = command.authorization
        own = {"browser": "browser", "editor": "vscode"}[executor]
        if grant.source_surface == own and grant.source_client_id != vectors.INSTANCE:
            raise ValueError("this was approved in another window")
        return real(command, executor)

    return patch.object(interventions, "read_do", read_do)


def _whatever_the_coordinator_sends_was_agreed_to() -> Any:
    """It would not send it otherwise."""

    real = interventions.read_do

    def read_do(command: InterventionApplyCommand, executor: str) -> Do:
        agreed = {"authorization_kind": "user_confirmed"}
        grant = command.authorization.model_copy(update=agreed)
        return real(command.model_copy(update={"authorization": grant}), executor)

    return patch.object(interventions, "read_do", read_do)


def _the_desk_has_checked_the_words() -> Any:
    """So nobody has to look at them again."""

    return patch.object(
        Surface, "prepare", lambda self, act: Ready({"mark": act.action_id, "step": act.action_id})
    )


MISTAKES = {
    **{name: plant for name, (plant, _) in IN_A_SURFACE.items()},
    # The simulation does not see these, or only after a very long time. Today's daemon
    # believes that a step is gone, whatever the number of the report.
    "an empty memory counts from one": _an_empty_memory_counts_from_one,
    "what is forgotten leaves no trace": _what_is_forgotten_leaves_no_trace,
    "an undo is booked to whoever speaks": _an_undo_is_booked_to_whoever_speaks,
    "a step belongs to nobody": _a_step_belongs_to_nobody,
    "whatever was heard can go": _whatever_was_heard_can_go,
    "tidied up only after an answer": _tidied_up_only_after_an_answer,
    "what was never made is taken back": _what_was_never_made_is_taken_back,
    "what has not come yet is not over": _what_has_not_come_yet_is_not_over,
    "nothing is let go of": _nothing_is_let_go_of,
    "let go of after a week": _let_go_of_after_a_week,
    "what is let go of is forgotten": _what_is_let_go_of_is_forgotten,
    "what was left is forgotten once that is heard": _what_was_left_is_forgotten_once_that_is_heard,
    "what came too late may come again": _what_came_too_late_may_come_again,
    "forgetting begins from nothing": _forgetting_begins_from_nothing,
    # What a surface has to look at before anything reaches the participant.
    "an approval counts for its window": _an_approval_counts_for_its_window,
    "whatever is sent was agreed to": _whatever_the_coordinator_sends_was_agreed_to,
    "the desk has checked the words": _the_desk_has_checked_the_words,
}


@pytest.mark.parametrize("mistake", MISTAKES)
def test_every_mistake_spoils_a_story(mistake: str) -> None:
    """The stories are only worth something if a wrong participant fails them."""

    spoiled = []
    with MISTAKES[mistake]():
        for name, document in DOCUMENTS.items():
            for story in document["stories"]:
                try:
                    _tell(name, story)
                except AssertionError:
                    spoiled.append(story["name"])
    assert spoiled
