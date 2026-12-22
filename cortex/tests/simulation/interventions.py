"""One Mac under stress: the real coordinator, two surfaces, a hostile network.

Everything the daemon does to change a browser or an editor goes through
``InterventionTransactionCoordinator``. This story runs that class unchanged,
with its real manifests, authorizations and receipts, against surfaces that
follow the ``countermand`` journal, exactly as the browser and editor
extensions do. Their conformance to the same journal is checked separately by
the vectors in ``protocol/vectors``.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from countermand import Again, Change, Entry, Go, Journal, Nothing, Phase, Reverse
from countermand.lab import Broken, Crash, Flight, Move, Tape, Weather, World, drive

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction, UIPlan
from cortex.libs.schemas.intervention_transaction import (
    ActionReceipt,
    InterventionApplyCommand,
    InterventionAuthorizationRequest,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
    InterventionTransactionJournal,
)
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.transaction import (
    InterventionTransactionCoordinator,
    build_action_manifest,
)

DESK = "desk"
CHROME = "chrome"
EDITOR = "vscode"
_EPOCH_MS = 1_900_000_000_000
_BOOT = UUID("00000000-0000-0000-0000-000000000006")
FINISHED = frozenset({"restored", "abandoned", "failed"})


class CrashingStore:
    """The coordinator's durable store, with the power cut on either side of a write."""

    def __init__(self, world: World) -> None:
        self._world = world
        self._kept = InterventionTransactionJournal()

    async def load(self) -> InterventionTransactionJournal:
        return self._kept.model_copy(deep=True)

    async def save(self, journal: InterventionTransactionJournal) -> None:
        self._world.may_crash(DESK, "before the write")
        self._kept = journal.model_copy(deep=True)
        self._world.may_crash(DESK, "after the write")


@dataclass
class Surface:
    """A browser profile or an editor window."""

    name: str
    executor: str
    world: World
    clock: FakeClock
    kept: dict[str, Entry] = field(default_factory=dict)
    kept_latest: int = 0
    outbox: list[InterventionReceiptBatch] = field(default_factory=list)
    attempts: Counter[str] = field(default_factory=Counter)
    standing: set[str] = field(default_factory=set)
    """Changes a person could see right now."""
    made: Counter[str] = field(default_factory=Counter)
    journal: Journal = field(init=False)

    def __post_init__(self) -> None:
        self.wake()

    def wake(self) -> None:
        """Start again from what survived."""

        self.journal = Journal(self.kept.values(), latest=self.kept_latest, keep=self._keep)

    def _keep(self, change: Change) -> None:
        self.kept_latest = change.latest
        if change.put is not None:
            self.kept[change.put.step] = change.put
        for step in change.drop:
            self.kept.pop(step, None)

    def apply(self, command: InterventionApplyCommand) -> InterventionReceiptBatch | None:
        grant = command.authorization
        digest = command.manifest.manifest_sha256
        now = self.clock.unix_ms()
        receipts: list[ActionReceipt] = []
        for action in command.actions:
            if action.executor != self.executor:
                continue
            step = action.action_id
            answer = self.journal.admit(
                step, grant.authorization_id, digest, grant.expires_at_unix_ms, now
            )
            if isinstance(answer, Again):
                receipts.append(self._receipt(command, step, "apply", "already_complete", {"tab": 1}))
                continue
            if not isinstance(answer, Go):
                if answer.entry is None:
                    continue
                unsure = answer.entry.phase is Phase.BEGUN
                receipts.append(
                    self._receipt(
                        command, step, "apply", "failed",
                        {"cortexEffectMayExist": True} if unsure else {"noEffect": True},
                    )
                )
                continue
            self.journal.begin(
                step, grant.authorization_id, digest, grant.expires_at_unix_ms, {"tab": 1}, now
            )
            self.world.may_crash(self.name, f"{step} written down, not made")
            self.standing.add(step)
            self.made[step] += 1
            self.world.may_crash(self.name, f"{step} made, not recorded")
            self.journal.finish(step, "seen", now)
            receipts.append(self._receipt(command, step, "apply", "succeeded", {"tab": 1}))
        return self._batch(command.manifest.intervention_id, digest, grant.authorization_id, receipts)

    def restore(self, command: InterventionRestoreCommand) -> InterventionReceiptBatch | None:
        phase = "compensate" if command.reason == "partial_compensation" else "restore"
        now = self.clock.unix_ms()
        receipts: list[ActionReceipt] = []
        for action in command.actions:
            if action.owner_client_instance_id != self.name:
                continue
            step = action.action_id
            answer = self.journal.recall(
                step,
                action.original_authorization_id,
                command.manifest_sha256,
                _permission_end(action, now),
                now,
            )
            if isinstance(answer, Reverse):
                self.standing.discard(step)
                self.world.may_crash(self.name, f"{step} undone, not recorded")
                self.journal.undone(step, now)
                receipts.append(self._receipt(command, step, phase, "succeeded", {"tab": 1}))
            elif isinstance(answer, Nothing):
                receipts.append(
                    self._receipt(command, step, phase, "already_complete", {"noEffect": True})
                )
        return self._batch(
            command.intervention_id, command.manifest_sha256, command.restore_id, receipts
        )

    def acknowledge(self, command_id: str, state: str) -> None:
        if state not in {"applied", "partial", "failed", "restored", "restore_failed"}:
            return
        self.outbox = [batch for batch in self.outbox if batch.authorization_id != command_id]
        if state == "restored":
            for entry in self.journal:
                self.journal.settle(entry.step, self.clock.unix_ms())

    def _batch(
        self, intervention: str, digest: str, command_id: str, receipts: list[ActionReceipt]
    ) -> InterventionReceiptBatch | None:
        if not receipts:
            return None
        batch = InterventionReceiptBatch(
            intervention_id=intervention,
            manifest_sha256=digest,
            authorization_id=command_id,
            receipts=tuple(receipts),
        )
        self.outbox.append(batch)
        self.world.may_crash(self.name, "receipt queued, not sent")
        return batch

    def _receipt(
        self,
        command: InterventionApplyCommand | InterventionRestoreCommand,
        step: str,
        phase: str,
        status: str,
        inverse: dict[str, Any],
    ) -> ActionReceipt:
        if isinstance(command, InterventionApplyCommand):
            intervention = command.manifest.intervention_id
            digest = command.manifest.manifest_sha256
            command_id = command.authorization.authorization_id
        else:
            intervention = command.intervention_id
            digest = command.manifest_sha256
            command_id = command.restore_id
        key = f"{command_id}:{step}:{phase}"
        self.attempts[key] += 1
        attempt = self.attempts[key]
        worked = status != "failed"
        wall, mono = self.clock.unix_ms(), self.clock.monotonic_ns()
        return ActionReceipt(
            receipt_id=f"rcpt_{hashlib.sha256(f'{self.name}:{key}:{attempt}'.encode()).hexdigest()[:24]}",
            intervention_id=intervention,
            authorization_id=command_id,
            manifest_sha256=digest,
            action_id=step,
            phase=phase,
            attempt=attempt,
            idempotency_key=f"{key}:{attempt}",
            status=status,
            started_at_unix_ms=wall,
            ended_at_unix_ms=wall,
            started_at_mono_ns=mono,
            ended_at_mono_ns=mono,
            duration_ms=0,
            boot_id=self.clock.boot_id,
            inverse_payload_json=json.dumps(inverse, sort_keys=True, separators=(",", ":")),
            verification="verified" if worked else "failed",
            after_fingerprint=hashlib.sha256(f"{key}:{attempt}".encode()).hexdigest() if worked else None,
            error_code=None if worked else "not_done",
            error_message=None if worked else "not done",
        )


def _permission_end(action: Any, now: int) -> int:
    """The end of the permission being taken back, or the latest it could be."""

    stated = getattr(action, "original_expires_at_unix_ms", None)
    return int(stated) if stated is not None else now + 300_000


class InterventionStory:
    """Propose, apply, change your mind, crash, reconnect; then look around."""

    def __init__(self, tape: Tape, weather: Weather) -> None:
        self.world = World(tape, weather.some_of(tape))
        self.clock = FakeClock(wall_unix_ms=_EPOCH_MS, mono_ns=1_000_000_000, _boot_id=_BOOT)
        self.store = CrashingStore(self.world)
        self.surfaces = {
            CHROME: Surface("chrome_instance_01", "browser", self.world, self.clock),
            EDITOR: Surface("vscode_instance_01", "editor", self.world, self.clock),
        }
        self.by_instance = {surface.name: end for end, surface in self.surfaces.items()}
        self.pending: dict[str, InterventionRestoreCommand] = {}
        self.deadline: tuple[int, str] | None = None
        self.stale: set[str] = set()
        self.can_undo = tape.chance(0.6)
        self.can_restart = tape.chance(0.5)
        self.can_drop = tape.chance(0.6)
        self.coordinator = self._coordinator()
        self._propose()

    # -- setting up --------------------------------------------------------

    def _coordinator(self) -> InterventionTransactionCoordinator:
        self.policy = ConsentPolicy()
        return InterventionTransactionCoordinator(
            ConsentLadder(policy=self.policy, clock=self.clock),
            store=self.store,
            clock=self.clock,
            execution_mode="authorized",
        )

    def _propose(self) -> None:
        calm, self.world.calm = self.world.calm, True
        manifest = build_action_manifest(
            _plan(), [], consent_policy=self.policy, clock=self.clock
        )
        self.intervention_id = manifest.intervention_id
        drive(self.coordinator.register_proposal(manifest))
        drive(self.coordinator.mark_delivered(self.intervention_id))
        command = drive(
            self.coordinator.authorize_and_consume(
                InterventionAuthorizationRequest(
                    authorization_request_id="req_1",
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
        self.world.calm = calm
        self.deadline = (grant.expires_at_unix_ms, grant.authorization_id)
        for end in self.surfaces:
            self.world.send(DESK, end, ("apply", command), "do it")

    # -- what can happen ---------------------------------------------------

    def moves(self) -> Sequence[Move]:
        moves = [
            Move(flight.label, self._deliver(flight), 6) for flight in self.world.arrivals()
        ]
        moves.append(Move("a moment passes", self._wait, 3))
        if self.stale:
            moves.append(Move("reconnect", self._reconnect, 4))
        if self.can_undo:
            moves.append(Move("undo", self._undo))
        if self.can_restart:
            moves.append(Move("the daemon restarts", self._restart))
        if self.can_drop:
            moves.extend(
                Move(f"{end} loses its connection", self._drop(end)) for end in self.surfaces
            )
        return moves

    def _wait(self) -> None:
        self._advance(self.world.tape.pick([5, 200, 3_000, 12_000]))

    def _advance(self, milliseconds: int) -> None:
        self.world.pass_time(milliseconds)
        self.clock.advance(wall_ms=milliseconds, monotonic_ns=milliseconds * 1_000_000)
        if self.deadline and self.clock.unix_ms() >= self.deadline[0]:
            _, grant = self.deadline
            self.deadline = None
            self._at_the_desk(
                lambda: self._take_back(
                    drive(self.coordinator.compensate_partial_dispatch(grant, reason="no receipt"))
                )
            )

    def _undo(self) -> None:
        self.can_undo = False
        self.world.note(DESK, "undo pressed")
        self._at_the_desk(
            lambda: self._take_back(
                drive(self.coordinator.request_restore(self.intervention_id, reason="user_undo"))
            )
        )

    def _restart(self) -> None:
        self.can_restart = False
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
            for batch in self.surfaces[end].outbox:
                self.world.send(end, DESK, ("receipt", batch), "receipt")
            for command in list(self.pending.values()):
                if any(a.owner_client_instance_id == self.surfaces[end].name for a in command.actions):
                    self.world.send(DESK, end, ("restore", command), "take it back")

    # -- the desk ----------------------------------------------------------

    def _at_the_desk(self, work: Callable[[], None]) -> None:
        try:
            work()
        except Crash:
            self._desk_dies()

    def _desk_dies(self) -> None:
        self.world.note(DESK, "restart", "crash")
        self.deadline = None
        self.pending.clear()
        for end in self.surfaces:
            self._cut(end)
        self.coordinator = self._coordinator()

        def recover() -> None:
            for command in drive(self.coordinator.recover_unfinished()):
                self._take_back(command)

        self._at_the_desk(recover)

    def _take_back(self, command: InterventionRestoreCommand | None) -> None:
        if command is None:
            return
        owners = {a.action_id: a.owner_client_instance_id for a in command.actions}
        drive(self.coordinator.bind_dispatch_targets(command.restore_id, owners))
        self.pending[command.restore_id] = command
        for instance in sorted(set(owners.values())):
            self.world.send(DESK, self.by_instance[instance], ("restore", command), "take it back")

    # -- arrivals ----------------------------------------------------------

    def _deliver(self, flight: Flight) -> Callable[[], None]:
        def act() -> None:
            kind, body = self.world.receive(flight)
            if flight.target == DESK:
                self._at_the_desk(lambda: self._receipt(flight.source, body))
                return
            surface = self.surfaces[flight.target]
            try:
                if kind == "state":
                    surface.acknowledge(*body)
                    return
                batch = surface.apply(body) if kind == "apply" else surface.restore(body)
                if batch is not None:
                    self.world.send(flight.target, DESK, ("receipt", batch), "receipt")
            except Crash:
                surface.wake()
                self._cut(flight.target)

        return act

    def _receipt(self, end: str, batch: InterventionReceiptBatch) -> None:
        surface = self.surfaces[end]
        try:
            state, compensation = drive(
                self.coordinator.record_receipts(
                    batch,
                    source_client_type="chrome" if end == CHROME else "vscode",
                    source_client_id=surface.name,
                )
            )
        except ValueError:
            return
        name = str(getattr(state, "value", state))
        if name in {"restored", "applied"}:
            self.pending.pop(batch.authorization_id, None)
        for other in self.surfaces:
            self.world.send(DESK, other, ("state", (batch.authorization_id, name)), name)
        self._take_back(compensation)

    # -- the promises ------------------------------------------------------

    def state(self) -> str:
        transaction = drive(self.coordinator.get_transaction(self.intervention_id))
        if transaction is None:
            return "forgotten"
        return str(getattr(transaction.state, "value", transaction.state))

    def check(self) -> None:
        for surface in self.surfaces.values():
            for step, count in surface.made.items():
                if count > 1:
                    raise Broken("made at most once", f"{step} was made {count} times")

    def finish(self) -> None:
        self.world.heal()
        for _ in range(8):
            while arrivals := self.world.arrivals():
                self._deliver(self.world.tape.pick(arrivals))()
            self._advance(31_000)
            self.stale.update(self.surfaces)
            self._reconnect()
            if not self.world.in_flight:
                break
        state = self.state()
        standing = sorted(step for s in self.surfaces.values() for step in s.standing)
        if state in FINISHED and standing:
            raise Broken("undone means gone", f"the desk says {state}, but {standing} still stand")
        if state == "applied" and len(standing) != 2:
            raise Broken("applied means there", f"the desk says applied, but only {standing} stand")
        if state not in FINISHED | {"applied", "forgotten"}:
            raise Broken("every story ends", f"still {state} after the world healed")


def _plan() -> InterventionPlan:
    return InterventionPlan(
        intervention_id="int_simulated",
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
                target="/tmp/workspace/main.py:12", label="Show the file",
                reason="Return to the line", reversible=True,
            ),
        ],
        consent_level="preview",
    )
