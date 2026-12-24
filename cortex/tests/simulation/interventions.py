"""One Mac under stress: the real coordinator, two surfaces, a hostile network.

Everything the daemon does to change a browser or an editor goes through
``InterventionTransactionCoordinator``, and everything a surface does about it
goes through ``countermand.Participant``. This story runs both unchanged, with
real manifests, authorizations and receipts. Only what lies around them is
played: the connection, the clock, the disk, the screen, and a person who may
use what was opened for them.

The extensions run the same participant in TypeScript. The stories in
``contracts/participant`` hold the two to the same behaviour.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.journal import Change, Inverse, Journal, Kept, Phase
from countermand.lab import Broken, Crash, Flight, Move, Tape, Weather, World, drive
from countermand.participant import (
    WORD_HOLDS_MS,
    Absent,
    Do,
    Gone,
    Left,
    Made,
    Moment,
    Participant,
    Ready,
    Refused,
    Report,
    Standing,
    Stuck,
    Undone,
    same_moment,
)

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction, UIPlan
from cortex.libs.schemas.intervention_transaction import (
    InterventionApplyCommand,
    InterventionAuthorizationRequest,
    InterventionLifecycleState,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.transaction import (
    InterventionTransactionCoordinator,
    build_action_manifest,
)
from cortex.tests.simulation.wire import (
    ASKED_FOR,
    batch_of,
    confirmed,
    read_do,
    read_undo,
    released,
    state_frame,
    word_receipt,
)

DESK = "desk"
CHROME = "chrome"
EDITOR = "vscode"
_EPOCH_MS = 1_900_000_000_000
NOTHING_STANDS = frozenset({"restored", "failed", "abandoned"})
"""States in which the desk claims that nothing of Cortex's stands."""
STANDS = frozenset({"applied", "kept"})
"""States in which it claims that everything does."""
CLOSED = frozenset({"failed", "restored", "kept", "abandoned"})
"""States in which it wants nothing more from anybody."""

MADE_ONCE = "made at most once"
GONE = "undone means gone"
THERE = "applied means there"
ENDS = "every story ends"
HEARD = "every report is heard"
IN_USE = "nobody loses what they use"
BELIEVED = "a true report is believed"
ACCEPTED = "an accepted change stays"
FORGOTTEN = "nothing is remembered for ever"
NEW = "what is new is not shut out"
PROMISES = (MADE_ONCE, GONE, THERE, ENDS, HEARD, IN_USE, BELIEVED, ACCEPTED, FORGOTTEN, NEW)


def statement(receipt: Mapping[str, Any]) -> tuple[str, ...]:
    """What a receipt says, apart from its number and its time."""

    said = "authorization_id", "action_id", "phase", "status", "verification_detail"
    return tuple(str(receipt[word]) for word in said)


# -- a surface ----------------------------------------------------------------


@dataclass
class Thing:
    """Something Cortex put on the screen: a tab behind, or a file in front."""

    step: str
    mark: str
    shown_at: int
    read: bool = False
    """The person looked at it."""
    changed: bool = False
    """The person made it their own: another page, an edit."""
    spared: bool = False
    """It was in use when an undo came that nobody had just asked for."""


@dataclass
class Surface:
    """A browser profile or an editor window, with its participant.

    ``kept`` and the screen outlive a crash. The participant does not.
    """

    end: str
    name: str
    executor: str
    world: World
    clock_: FakeClock
    kept: Kept = field(default_factory=Kept)
    screen: list[Thing] = field(default_factory=list)
    made: Counter[str] = field(default_factory=Counter)
    marks: int = 0
    obstacles: int = 0
    """How many of the next undos fail."""
    asked: bool = False
    """Whether the person has just asked for the undo at hand, read off the command."""
    taken_from_the_person: list[str] = field(default_factory=list)
    troubles: list[str] = field(default_factory=list)
    journal: Journal = field(init=False)
    participant: Participant = field(init=False)

    def __post_init__(self) -> None:
        self.wake()

    def wake(self) -> None:
        """Start again from what survived."""

        self.journal = Journal(self.kept, keep=self._keep)
        self.participant = Participant(self.journal, effects=self, host=self)

    def _keep(self, change: Change) -> None:
        what = "nothing" if change.put is None else f"{change.put.step} {change.put.phase}"
        self.world.may_crash(self.end, f"before writing {what}")
        self.kept = self.kept.after(change)
        self.world.may_crash(self.end, f"after writing {what}")

    @property
    def is_done(self) -> bool:
        """Nothing is left to do or to say. Of what stays in its place it still has the name."""

        return all(entry.phase is Phase.LEFT and entry.word is None for entry in self.kept.entries)

    # -- what arrives

    def receive(self, kind: str, body: Any) -> None:
        if kind == "do":
            self.participant.do(read_do(body, self.executor))
        elif kind == "undo":
            ago = self._now() - body.requested_at_unix_ms
            self.asked = body.reason in ASKED_FOR and 0 <= ago < WORD_HOLDS_MS
            self.participant.undo(read_undo(body, self.name))
        elif kind == "forget":
            self.participant.forget()
        else:
            self.participant.heard(confirmed(body, self.journal))
            self.participant.release(released(body, self.journal))

    # -- the effects

    def prepare(self, act: Any) -> Ready:
        # Whatever its schema refuses is refused once more where it would be done.
        SuggestedAction.model_validate(act.parameters["suggested_action"])
        self.marks += 1
        return Ready({"mark": f"{self.end}-{self.marks}", "step": act.action_id})

    def make(self, act: Any, inverse: Inverse, amend: Callable[[Inverse], None]) -> Made:
        self.world.may_crash(self.end, f"{act.action_id} written down, not made")
        thing = Thing(act.action_id, inverse["mark"], self._now())
        self.screen.append(thing)
        self.made[act.action_id] += 1
        self.world.may_crash(self.end, f"{act.action_id} made, not written down")
        amend({**inverse, "found": True})
        return Made("Opened", {"mark": thing.mark})

    def find(self, inverse: Inverse) -> Standing | Absent:
        thing = self._thing(inverse)
        return Absent() if thing is None else Standing({**inverse, "found": True})

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        thing = self._thing(inverse)
        if thing is None:
            return Gone("It was closed already", None)
        in_use = self._in_use(thing)
        if thing.changed or (in_use and not asked):
            thing.spared = in_use and not self.asked
            return Left("It is in use", None)
        if self.obstacles:
            self.obstacles -= 1
            return Stuck("busy", "It did not close")
        self.world.may_crash(self.end, f"{thing.step} about to be taken back")
        self.screen.remove(thing)
        if thing.changed or (in_use and not self.asked):
            self.taken_from_the_person.append(thing.step)
        self.world.may_crash(self.end, f"{thing.step} taken back, not written down")
        return Undone("Closed again", {"mark": thing.mark})

    def _in_use(self, thing: Thing) -> bool:
        """Whether taking it away would take something from the person.

        An editor has one file in sight, and whoever stays there uses it. A page opens behind
        what somebody is doing, and they use it once they have looked at it.
        """

        if self.executor == "browser":
            return thing.read
        stays = thing.read or not same_moment(thing.shown_at, self._now())
        return stays and thing is self.screen[-1]

    def _thing(self, inverse: Inverse) -> Thing | None:
        return next((thing for thing in self.screen if thing.mark == inverse["mark"]), None)

    # -- everything else a participant needs

    def _now(self) -> int:
        return self.clock_.unix_ms()

    def clock(self) -> Moment:
        return Moment(self.clock_.unix_ms(), self.clock_.monotonic_ns())

    def gate(self, command: Do) -> Refused | None:
        return None

    def word(self, report: Report) -> dict[str, Any]:
        written = f"{self.end}:{report.step.step}:{report.to}:{report.number}:{self._now()}"
        return word_receipt(
            report,
            boot_id=UUID(bytes=hashlib.md5(self.end.encode()).digest()),
            now=self.clock(),
            receipt_id=f"rcpt_{hashlib.sha256(written.encode()).hexdigest()[:32]}",
        )

    def send(self, body: dict[str, Any]) -> None:
        self.world.may_crash(self.end, "report written down, not sent")
        self.world.send(self.end, DESK, ("receipt", batch_of(body)), f"receipt {body['status']}")

    def trouble(self, error: Exception) -> None:
        self.troubles.append(repr(error))


class CrashingStore:
    """The coordinator's durable store. It can die on either side of a write.

    What was not written firmly outlives the process, but not a power cut.
    """

    def __init__(self, world: World) -> None:
        self._world = world
        self._disk: dict[str, str] = {}
        self.told: frozenset[tuple[str, ...]] = frozenset()
        """What the desk was really told, word for word."""
        self._firm = self._disk, self.told
        self.accepted = False
        """It said once that everything was applied."""

    def cut_the_power(self) -> None:
        self._disk, self.told = self._firm

    async def load(self) -> InterventionTransactionJournal:
        return InterventionTransactionJournal(
            transactions={
                name: InterventionTransaction.model_validate_json(text)
                for name, text in self._disk.items()
            }
        )

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        self._world.may_crash(DESK, "before the write")
        written = {item.intervention_id: item.model_dump_json() for item in changed}
        everything = {**self._disk, **written}
        self._disk = {name: text for name, text in everything.items() if name not in forgotten}
        said = (receipt.model_dump(mode="json") for item in changed for receipt in item.receipts)
        self.told |= {statement(receipt) for receipt in said}
        self.accepted = self.accepted or any(name_of(i.state) == "applied" for i in changed)
        if firm:
            self._firm = self._disk, self.told
        self._world.may_crash(DESK, "after the write")


def name_of(state: InterventionLifecycleState | str) -> str:
    return InterventionLifecycleState(state).value


# -- the story ----------------------------------------------------------------


class InterventionStory:
    """Propose, apply, use it, change your mind, crash, reconnect; then look around."""

    def __init__(self, tape: Tape, weather: Weather) -> None:
        self.world = World(tape, weather.some_of(tape))
        self.clock = FakeClock(wall_unix_ms=_EPOCH_MS, mono_ns=1_000_000_000, _boot_id=_boot(0))
        self.store = CrashingStore(self.world)
        self.surfaces = {
            CHROME: Surface(CHROME, "chrome_instance_01", "browser", self.world, self.clock),
            EDITOR: Surface(EDITOR, "vscode_instance_01", "editor", self.world, self.clock),
        }
        self.by_instance = {surface.name: end for end, surface in self.surfaces.items()}
        self.intervention_id = "int_simulated"
        self.deadline: tuple[int, str] | None = None
        self.stale: set[str] = set()
        self.restarts = 0
        self.pressed = False
        """The person asked for all of it back."""
        self.closed = 0
        """How many things the person closed without the help of Cortex."""
        self.failed = False
        """The desk said that something could not be taken back."""
        self.can_undo = tape.chance(0.6)
        self.can_restart = tape.chance(0.5)
        self.can_drop = tape.chance(0.6)
        self.can_take_long = tape.chance(0.4)
        self.power_can_fail = tape.chance(0.3)
        self.can_use = tape.chance(0.6)
        self.surfaces[CHROME].obstacles = int(tape.chance(0.4))
        self.surfaces[EDITOR].obstacles = int(tape.chance(0.2))
        self.coordinator = self._coordinator()
        self._propose()

    # -- setting up --------------------------------------------------------

    def _coordinator(self) -> InterventionTransactionCoordinator:
        self.policy = ConsentPolicy()
        return InterventionTransactionCoordinator(
            ConsentLadder(policy=self.policy),
            store=self.store,
            clock=self.clock,
            execution_mode="authorized",
        )

    def _propose(self) -> None:
        calm, self.world.calm = self.world.calm, True
        manifest = build_action_manifest(
            _plan(self.intervention_id), [], consent_policy=self.policy, clock=self.clock
        )
        drive(self.coordinator.register_proposal(manifest))
        drive(self.coordinator.mark_delivered(self.intervention_id))
        command = drive(
            self.coordinator.authorize_and_consume(
                InterventionAuthorizationRequest(
                    authorization_request_id=f"req_{manifest.intervention_id}",
                    intervention_id=manifest.intervention_id,
                    manifest_sha256=manifest.manifest_sha256,
                    approved_action_ids=("open_docs", "show_file"),
                    source_surface="browser",
                    requested_at_unix_ms=self.clock.unix_ms(),
                    requested_at_mono_ns=self.clock.monotonic_ns(),
                    boot_id=self.clock.boot_id,
                ),
                source_client_id="chrome_instance_01",
            )
        )
        assert isinstance(command, InterventionApplyCommand), command
        grant = command.authorization
        owners = {
            action.action_id: next(
                s.name for s in self.surfaces.values() if s.executor == action.executor
            )
            for action in command.actions
        }
        drive(self.coordinator.bind_dispatch_targets(grant.authorization_id, owners))
        for surface in self.surfaces.values():
            surface.participant.connected(str(self.clock.boot_id))
        self.world.calm = calm
        self.deadline = (grant.expires_at_unix_ms, grant.authorization_id)
        for end in self.surfaces:
            self.world.send(DESK, end, ("do", command), "do it")

    # -- what can happen ---------------------------------------------------

    def moves(self) -> Sequence[Move]:
        moves = [
            Move(flight.label, self._deliver(flight), 6) for flight in self.world.arrivals()
        ]
        moves.append(Move("a moment passes", self._wait, 3))
        if self.can_take_long:
            moves.append(Move("a quarter of an hour passes", self._take_a_break))
        if self.stale:
            moves.append(Move("reconnect", self._reconnect, 4))
        if self.failed:
            moves.append(Move("the person tries again", self._try_again, 3))
        if self.can_undo:
            moves.append(Move("undo", self._undo))
        if self.can_restart:
            moves.append(Move("the daemon restarts", self._restart))
        if self.power_can_fail:
            moves.append(Move("the power fails", self._power_cut))
        if self.can_drop:
            moves.extend(
                Move(f"{end} loses its connection", self._drop(end)) for end in self.surfaces
            )
        if self.can_use:
            moves.extend(
                Move("the person", self._use(surface, thing), 2)
                for surface in self.surfaces.values()
                for thing in surface.screen
            )
        return moves

    def _wait(self) -> None:
        self._advance(self.world.tape.pick([5, 200, 3_000, 12_000]))

    def _take_a_break(self) -> None:
        """So long after they have asked for something, the word of a person counts no more."""

        self.can_take_long = False
        self._advance(15 * 60_000)

    def _advance(self, milliseconds: int) -> None:
        self.world.pass_time(milliseconds)
        self.clock.advance(wall_ms=milliseconds, monotonic_ns=milliseconds * 1_000_000)
        if self.deadline and self.clock.unix_ms() >= self.deadline[0]:
            _, grant = self.deadline
            self.deadline = None
            self._at_the_desk(lambda: self._take_back(drive(self.coordinator.give_up(grant))))
        self._at_the_desk(self._close_what_is_over)

    def _close_what_is_over(self) -> None:
        for closed in drive(self.coordinator.close_what_is_over()):
            for end in self.surfaces:
                self._say_it_is_kept(closed, end)

    def _say_it_is_kept(self, closed: InterventionTransaction, end: str) -> None:
        frame = {
            "intervention_id": closed.intervention_id,
            "authorization_id": None,
            "manifest_sha256": closed.manifest.manifest_sha256,
            "state": name_of(closed.state),
            "receipt_results": [],
        }
        self.world.send(DESK, end, ("state", frame), frame["state"])

    def _undo(self) -> None:
        self.can_undo = False
        if self.state() not in NOTHING_STANDS | CLOSED:
            self.world.note(DESK, "undo pressed")
            self._ask_back()

    def _try_again(self) -> None:
        self.failed = False
        self.world.note(DESK, "the person tries again")
        self._ask_back()

    def _ask_back(self) -> None:
        self.pressed = True
        self._at_the_desk(
            lambda: self._take_back(drive(self.coordinator.undo(self.intervention_id)))
        )

    def _use(self, surface: Surface, thing: Thing) -> Callable[[], None]:
        def act() -> None:
            self.can_use = False
            how = self.world.tape.pick(["reads it", "makes it their own", "closes it"])
            self.world.note(surface.end, f"the person {how}")
            if how == "closes it":
                surface.screen.remove(thing)
                self.closed += 1
            else:
                thing.read = True
                thing.changed = how == "makes it their own"

        return act

    def _restart(self) -> None:
        self.can_restart = False
        self._desk_dies()

    def _power_cut(self) -> None:
        """Everybody dies at once.

        A surface has everything it wrote down, and its screen comes back with the
        session. The daemon has only what it wrote firmly.
        """

        self.power_can_fail = False
        self.store.cut_the_power()
        for surface in self.surfaces.values():
            self.world.note(surface.end, "the power fails", "crash")
            surface.wake()
        self._desk_dies()

    def _drop(self, end: str) -> Callable[[], None]:
        def act() -> None:
            self.can_drop = False
            self.world.note(end, "connection lost")
            self._cut(end)

        return act

    def _cut(self, end: str) -> None:
        self.world.reconnect(end)
        self.stale.add(end)

    def _reconnect(self) -> None:
        for end in sorted(self.stale):
            self.stale.discard(end)
            self.world.note(end, "connected again")
            self._meet(self.surfaces[end])

    def _meet(self, surface: Surface) -> None:
        self._at_the_desk(lambda: self._catch_up(surface))
        self._at(surface, lambda s: s.participant.connected(str(self.clock.boot_id)))

    def _catch_up(self, surface: Surface) -> None:
        """Whoever connects is told what is still asked of it, and what is over."""

        news = drive(self.coordinator.what_to_say(surface.name, just_connected=True))
        for command in news.undos:
            self._take_back(command, only=surface.end)
        for closed in news.kept:
            self._say_it_is_kept(closed, surface.end)

    # -- the desk ----------------------------------------------------------

    def _at_the_desk(self, work: Callable[[], None]) -> None:
        try:
            work()
        except Crash:
            self._desk_dies()

    def _desk_dies(self) -> None:
        self.world.note(DESK, "restart", "crash")
        self.restarts += 1
        self.clock._boot_id = _boot(self.restarts)
        self.deadline = None
        self.failed = False
        for end in self.surfaces:
            self._cut(end)
        self.coordinator = self._coordinator()
        self._at_the_desk(lambda: drive(self.coordinator.begin_again()))

    def _take_back(
        self, command: InterventionRestoreCommand | None, only: str | None = None
    ) -> None:
        if command is None:
            return
        owners = {a.action_id: a.owner_client_instance_id for a in command.actions}
        drive(self.coordinator.bind_dispatch_targets(command.restore_id, owners))
        for instance in sorted(set(owners.values())):
            if only in (None, self.by_instance[instance]):
                self.world.send(DESK, self.by_instance[instance], ("undo", command), "take it back")

    def _receipt(self, end: str, batch: InterventionReceiptBatch) -> None:
        name = self.surfaces[end].name
        answer = drive(self.coordinator.receive(batch, client_type=end, client_id=name))
        if answer.verdict == "unknown" or answer.state is None:
            raise Broken(BELIEVED, f"{batch.receipts[0].idempotency_key}: {answer.why}")
        state = name_of(answer.state)
        self.failed = state == "restore_failed"
        for other in self.surfaces:
            self.world.send(DESK, other, ("state", state_frame(batch, state)), state)
        self._take_back(answer.undo)

    # -- arrivals ----------------------------------------------------------

    def _deliver(self, flight: Flight) -> Callable[[], None]:
        def act() -> None:
            kind, body = self.world.receive(flight)
            if flight.target == DESK:
                self._at_the_desk(lambda: self._receipt(flight.source, body))
            else:
                self._at(self.surfaces[flight.target], lambda s: s.receive(kind, body))

        return act

    def _at(self, surface: Surface, work: Callable[[Surface], None]) -> None:
        try:
            work(surface)
        except Crash:
            surface.wake()
            self._cut(surface.end)

    # -- the promises ------------------------------------------------------

    def state(self) -> str:
        transaction = drive(self.coordinator.get_transaction(self.intervention_id))
        return name_of(transaction.state) if transaction else "forgotten"

    def check(self) -> None:
        for surface in self.surfaces.values():
            for step, count in surface.made.items():
                if count > 1:
                    raise Broken(MADE_ONCE, f"{step} was made {count} times")
            if surface.taken_from_the_person:
                raise Broken(IN_USE, f"{surface.taken_from_the_person} went while in use")
            if surface.troubles:
                raise Broken(ENDS, f"{surface.end} could not finish: {surface.troubles}")
            for entry in surface.kept.entries:
                if entry.phase is not Phase.BEGUN and entry.word is None and not entry.heard:
                    raise Broken(HEARD, f"{entry.step} is {entry.phase}, and no report says so")
                if entry.word and entry.heard and statement(entry.word.body) not in self.store.told:
                    raise Broken(HEARD, f"the desk never got report {entry.said} on {entry.step}")

    def finish(self) -> None:
        self.world.heal()
        for _ in range(12):
            self._deliver_everything()
            if self.state() in CLOSED and all(s.is_done for s in self.surfaces.values()):
                break
            if self.state() == "restore_failed":
                self._try_again()
            self._advance(45_000)
            for surface in self.surfaces.values():
                self._meet(surface)
        self._look_around()

    def _deliver_everything(self) -> None:
        while arrivals := self.world.arrivals():
            self._deliver(self.world.tape.pick(arrivals))()

    def _look_around(self) -> None:
        state = self.state()
        things = [thing for surface in self.surfaces.values() for thing in surface.screen]
        ours = [thing for thing in things if not thing.changed]
        if state in NOTHING_STANDS and any(not thing.spared for thing in ours):
            raise Broken(GONE, f"the desk says {state}, but {_names(ours)} still stand")
        if state in STANDS and (missing := 2 - len(things) - self.closed):
            raise Broken(THERE, f"the desk says {state}, but {missing} are missing")
        if state not in CLOSED:
            raise Broken(ENDS, f"still {state} after the world healed")
        if self.store.accepted and not self.pressed and state != "kept":
            raise Broken(ACCEPTED, f"nobody asked, and the desk says {state}")
        for surface in self.surfaces.values():
            if unheard := surface.journal.unheard():
                raise Broken(HEARD, f"{[e.step for e in unheard]} still waiting for an answer")
            if not surface.is_done:
                raise Broken(FORGOTTEN, f"{surface.end} still keeps {surface.kept.entries}")
            in_a_month = Journal(surface.kept)
            in_a_month.sweep(self.clock.unix_ms() + LET_GO_AFTER_MS)
            if len(in_a_month):
                raise Broken(FORGOTTEN, f"{surface.end} knows {list(in_a_month)} for ever")


def _names(things: Iterable[Thing]) -> str:
    return " and ".join(thing.step for thing in things)


def _boot(number: int) -> UUID:
    return UUID(int=0xB007 + number)


def _plan(intervention_id: str = "int_simulated") -> InterventionPlan:
    return InterventionPlan(
        intervention_id=intervention_id,
        level="overlay_only",
        situation_summary="The same error appears again and again.",
        headline="Open the page that explains it",
        primary_focus="The failing test",
        micro_steps=["Read the page"],
        ui_plan=UIPlan(show_overlay=True, intervention_type="overlay_only"),
        suggested_actions=[
            SuggestedAction(
                action_id="open_docs", action_type="open_url",
                target="https://example.com/reference", label="Open the reference",
                reason="It explains the error", reversible=True,
            ),
            SuggestedAction(
                action_id="show_file", action_type="resume_last_active_file",
                target="/workspace/main.py:12", label="Show the file",
                reason="Return to the line", reversible=True,
            ),
        ],
    )
