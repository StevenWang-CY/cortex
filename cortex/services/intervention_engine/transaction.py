"""The daemon's half of the undo protocol: lock, load, decide, write down, answer.

What a report proves, what becomes of an offer and what has to be taken back is decided
in ``countermand.coordinator``, by functions that know nothing of Cortex. This
module carries those decisions out on the daemon's own records, one at a time:

*   Nothing is told to anybody before it is on the disk for good, so that not even
    a power cut can take it back. A permission is used up there before there is a
    command that could be sent.
*   Memory holds only what the disk has confirmed. After any error it is thrown
    away and read again, because nobody can tell on which side of the write the
    error happened.
*   Whatever a participant can send gets an answer, and after the answer it need
    not send it again.
*   A change that was agreed to, and seen, stays. Only two things take it back, and only
    until it is kept: the person, and the loss of the consent it was made under.
*   Every state has an end, whatever the disk does. ``close_what_is_over`` finds by
    itself whatever has to go on, so nobody else has to remember anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal

from countermand.coordinator import (
    CLOSED,
    LONGEST_UNDO_MS,
    LONGEST_WAIT_MS,
    Act,
    State,
    Why,
    check,
    conclude,
    forgettable,
    settle,
)
from countermand.participant import Moment

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.ports.intervention_transaction_port import InterventionTransactionStore
from cortex.libs.schemas.intervention_transaction import (
    ActionManifest,
    AuthorizationDenied,
    ExecutorDispatchBinding,
    InterventionApplyCommand,
    InterventionAuthorizationRequest,
    InterventionLifecycleState,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
    InterventionTransaction,
    LifecycleTransition,
)
from cortex.services.consent.ladder import ConsentLadder, Withdrawals
from cortex.services.intervention_engine import approval, records
from cortex.services.intervention_engine.ages import Ages
from cortex.services.intervention_engine.manifest import build_action_manifest, check_manifest
from cortex.services.intervention_engine.reminders import Reminders
from cortex.services.intervention_engine.transaction_store import (
    InMemoryInterventionTransactionStore,
)
from cortex.services.presentation.story import what_may_stay

logger = logging.getLogger(__name__)

_Reason = Literal["user_undo", "system_cancelled", "partial_compensation"]
"""What a participant is told about an undo: a person wants it, the consent is gone, or
the approval has failed as a whole."""
_REASONS: Mapping[Why, _Reason] = {Why.ASKED: "user_undo", Why.WITHDRAWN: "system_cancelled"}

_NOTHING_THERE: Mapping[State, State] = {
    State.APPLYING: State.FAILED,
    # Everything was as it should be before anybody agreed.
    State.APPLIED: State.KEPT,
    State.RESTORE_FAILED: State.RESTORED,
}
"""What an offer becomes that has nothing to take back. If it is being taken back already,
whoever was asked has still to answer."""

_REPORTED: Mapping[State, str] = {
    State.APPLIED: "every step was seen",
    State.FAILED: "nothing was changed",
    State.RESTORED: "taken back",
    State.RESTORE_FAILED: "not everything could be taken back",
}

_ON_ITS_WAY_MS = 10_000
"""How long after a permission has ended a report about it may still be travelling."""


@dataclass(frozen=True, slots=True)
class ReceiptAnswer:
    """What became of a batch of receipts.

    However it turned out, the client need not send the batch again.
    """

    verdict: Literal["accepted", "seen", "unknown"]
    """``unknown``: it answers nothing this client was asked, or nobody here knows of it any
    more. Nothing of it was kept."""
    state: InterventionLifecycleState | None
    """Where the suggestion stands now. ``None`` if nobody here knows it."""
    undo: InterventionRestoreCommand | None = None
    """What has to be taken back because of it, written down but not sent yet."""
    why: str = ""
    """For a log, if the verdict is ``unknown``."""

    @property
    def over(self) -> bool:
        """Nobody will ask for these steps again. The client may forget them."""

        return self.state is None or State(self.state) in CLOSED


@dataclass(frozen=True, slots=True)
class ToSay:
    """What one client has to be told now."""

    undos: tuple[InterventionRestoreCommand, ...] = ()
    """Send them, although it may have had them before. It answers alike every time."""
    kept: tuple[InterventionTransaction, ...] = ()
    """Changes of its own that stay for good. It can forget how to take them back."""


class InterventionTransactionCoordinator:
    """The only one who can turn a suggestion into permission to change something."""

    def __init__(
        self,
        consent_ladder: ConsentLadder,
        *,
        store: InterventionTransactionStore | None = None,
        clock: Clock | None = None,
        execution_mode: str = "authorized",
        undo_minutes: int = 5,
        terminal_retention_days: int = 7,
        max_terminal_transactions: int = 200,
    ) -> None:
        if not 1 <= undo_minutes <= LONGEST_UNDO_MS // 60_000:
            raise ValueError("undo_minutes must be positive, and two days at most")
        if terminal_retention_days < 1 or max_terminal_transactions < 1:
            raise ValueError("terminal retention bounds must be positive")
        self._consent = consent_ladder
        self._store = store or InMemoryInterventionTransactionStore()
        self._clock = clock or SYSTEM_CLOCK
        self._execution_mode = execution_mode
        self._undo_ms = undo_minutes * 60_000
        self._keep_ms = terminal_retention_days * 86_400_000
        self._keep_at_most = max_terminal_transactions
        self._lock = asyncio.Lock()
        self._memory: dict[str, InterventionTransaction] | None = None
        self._ages = Ages(self._clock)
        self._reminders = Reminders(self._clock)
        self.set_aside = 0
        """How many stored transactions could not be believed when they were read last."""

    def set_execution_mode(self, mode: str) -> None:
        """Only ``authorized`` lets anybody agree to anything."""

        self._execution_mode = mode

    # -- offering ----------------------------------------------------------

    async def register_proposal(self, manifest: ActionManifest) -> InterventionTransaction:
        """Write a suggestion down before anybody can see it."""

        check_manifest(manifest)
        async with self._alone() as memory:
            known = memory.get(manifest.intervention_id)
            if known is not None:
                if known.manifest.manifest_sha256 != manifest.manifest_sha256:
                    raise ValueError("intervention_id already registered with a different manifest")
                return _copy(known)
            now = self._clock.unix_ms()
            offer = InterventionTransaction(
                intervention_id=manifest.intervention_id,
                manifest=manifest,
                created_at_unix_ms=now,
                updated_at_unix_ms=now,
                transitions=[self._step(None, State.PROPOSED, "written down", now)],
            )
            await self._commit(memory, offer)
            return offer

    async def mark_delivered(self, intervention_id: str) -> InterventionTransaction:
        """Somebody can see it now, and may agree to it."""

        async with self._alone() as memory:
            draft = _copy(memory[intervention_id])
            if draft.stage is not State.DELIVERED:
                self._move(draft, State.DELIVERED, "shown")
                # The only write that nobody is told of.
                await self._commit(memory, draft, firm=False)
            return draft

    async def offer_instead(self, manifest: ActionManifest) -> bool:
        """The same suggestion with other changes, or with the same ones for longer.

        Whoever has seen what stood there before names that with their press, and nothing comes of
        it. Returns whether this was still possible: once somebody has agreed, or it is over, a
        suggestion stays as it is.
        """

        check_manifest(manifest)
        async with self._alone() as memory:
            known = memory.get(manifest.intervention_id)
            if known is None or (self._time_left(known) or 0) <= 0 or known.authorizations:
                return False
            draft = _copy(known)
            draft.manifest = manifest
            self._touch(draft)
            await self._commit(memory, draft)
            return True

    # -- agreeing ----------------------------------------------------------

    async def authorize_and_consume(
        self, request: InterventionAuthorizationRequest, *, source_client_id: str | None
    ) -> InterventionApplyCommand | AuthorizationDenied:
        """Turn one press into one permission, already used when this returns.

        It covers everything that was on the card, in as many programs as that needs.
        Nobody can agree to a part of it, or to the same suggestion again.
        """

        async with self._alone() as memory, self._consent.held() as (policy, revision):
            now = Moment(self._clock.unix_ms(), self._clock.monotonic_ns())
            mode = self._execution_mode
            refused = approval.refuse(memory, request, policy, mode, self._clock, now)
            if refused is not None:
                return refused
            draft = _copy(memory[request.intervention_id])
            granted = approval.grant(
                request, revision=revision, source_client_id=source_client_id,
                clock=self._clock, now=now,
            )
            draft.authorizations.append(granted)
            self._move(draft, State.APPLYING, "somebody agreed")
            await self._commit(memory, draft)
            return InterventionApplyCommand(
                manifest=draft.manifest,
                authorization=granted.authorization,
                actions=draft.manifest.body.actions,
            )

    async def bind_dispatch_targets(
        self, command_id: str, action_client_instance_ids: Mapping[str, str]
    ) -> None:
        """Write down who is handed which step, before anybody is told.

        Receipts count only from there. Nobody else is handed a step after somebody has
        refused it, so find out first who can do it. An undo names whoever has to do it,
        so it needs no more than to be noted as said.

        Raises ``ValueError`` if the command must not be sent.
        """

        async with self._alone() as memory:
            wanted = dict(action_client_instance_ids)
            draft = _copy(records.belongs_to(memory, command_id))
            undo = records.undo_named(draft, command_id)
            if undo is not None:
                makers = {back.action_id: back.owner_client_instance_id for back in undo.actions}
                if not wanted or not wanted.items() <= makers.items():
                    raise ValueError("these steps were not made by whoever is to undo them")
                self._reminders.said(wanted.values(), command_id)
                return
            if records.lost_its_consent(draft, await self._consent.withdrawals()):
                if draft.stage is State.APPLYING:
                    self._settle(draft, Why.WITHDRAWN)
                    await self._commit(memory, draft)
                raise ValueError("consent was withdrawn before the command was sent")
            grant = records.permission(draft)
            if draft.stage is not State.APPLYING or grant is None:
                raise ValueError("this permission is not in use any more")
            if records.good_for(grant, self._clock) <= 0:
                raise ValueError("the permission has expired before the command was sent")
            if wanted.keys() != set(grant.authorized_action_ids):
                raise ValueError("a command is handed out as a whole")
            before = records.handed_out(draft)
            if before == wanted:
                return
            if before:
                raise ValueError("the command was handed to somebody else")
            draft.dispatch_history.append(
                ExecutorDispatchBinding(
                    command_id=command_id,
                    action_client_instance_ids=wanted,
                    bound_at_unix_ms=self._clock.unix_ms(),
                    bound_at_mono_ns=self._clock.monotonic_ns(),
                    boot_id=self._clock.boot_id,
                )
            )
            self._touch(draft)
            await self._commit(memory, draft)

    async def give_up(self, authorization_id: str) -> InterventionRestoreCommand | None:
        """The command did not reach everybody who is needed, or not in time.

        So this approval has failed as a whole, and whoever was handed a step is asked to
        take it back. If nobody was, nothing was done. Returns the undo to send.
        """

        async with self._alone() as memory:
            known = records.belongs_to(memory, authorization_id)
            if known.stage is State.APPLYING:
                draft = _copy(known)
                self._settle(draft, Why.OVER)
                await self._commit(memory, draft)
            return _under_way(memory.get(known.intervention_id))

    # -- hearing -----------------------------------------------------------

    async def receive(
        self, batch: InterventionReceiptBatch, *, client_type: str, client_id: str
    ) -> ReceiptAnswer:
        """Take in what a client reports, and draw the conclusion.

        All of a batch counts, or nothing of it. A receipt with a number that was
        used before changes nothing, whatever it says now.
        """

        async with self._alone() as memory:
            known = memory.get(batch.intervention_id)
            if known is None:
                return ReceiptAnswer("unknown", None, why="nobody here knows this suggestion")
            stamped = [
                receipt.model_copy(
                    update={"source_client_type": client_type, "source_client_id": client_id}
                )
                for receipt in batch.receipts
            ]
            fresh = records.news(known, stamped)
            if not fresh:
                return ReceiptAnswer("seen", InterventionLifecycleState(known.state))
            draft = _copy(known)
            draft.receipts.extend(fresh)
            wrong = records.objection(memory, draft, fresh)
            if wrong is not None:
                logger.warning("Receipts from %s were not taken: %s", client_type, wrong)
                return ReceiptAnswer("unknown", InterventionLifecycleState(known.state), why=wrong)
            self._touch(draft)
            self._conclude(draft)
            await self._commit(memory, draft)
            if draft.intervention_id not in memory:
                return ReceiptAnswer("unknown", None, why="this suggestion is too old by now")
        new_undo = draft.active_restore if draft.active_restore != known.active_restore else None
        return ReceiptAnswer("accepted", InterventionLifecycleState(draft.state), new_undo)

    def _conclude(self, draft: InterventionTransaction) -> None:
        """Go where the reports lead, if they lead anywhere."""

        command, steps = records.asked_last(draft)
        target = conclude(draft.stage, draft.evidence, to=command, steps=steps)
        if target is State.RESTORING:
            failed = draft.stage is State.APPLYING
            why = "not all of it worked" if failed else "something was made after all"
            self._take_back(draft, "partial_compensation", why)
        elif target is not None and target is not draft.stage:
            self._move(draft, target, _REPORTED[target])

    # -- taking back, and keeping ------------------------------------------

    async def undo(self, intervention_id: str) -> InterventionRestoreCommand | None:
        """The person wants it back. Returns the undo to send, if anything may be there.

        Every time they ask it is a new undo with a name of its own, also while another one
        is under way: that one may be old by now, or nobody had asked for it.
        """

        async with self._alone() as memory:
            await self._look_after(memory, Why.ASKED, intervention_id)
            return _under_way(memory.get(intervention_id))

    async def put_away(self, intervention_id: str) -> None:
        """The person wants to see no more of it.

        An offer is turned down, and a change that was accepted is kept. What is being made
        or taken back goes on without the card.
        """

        async with self._alone() as memory:
            await self._look_after(memory, Why.PUT_AWAY, intervention_id)

    async def abandon(self, intervention_id: str, reason: str) -> bool:
        """Close an offer that nobody has agreed to. Returns whether it was one."""

        async with self._alone() as memory:
            known = memory.get(intervention_id)
            if known is None or settle(known.stage, Why.PUT_AWAY) is not Act.ABANDON:
                return False
            draft = _copy(known)
            self._move(draft, State.ABANDONED, reason or "abandoned")
            await self._commit(memory, draft)
            return True

    async def stop(self) -> list[InterventionRestoreCommand]:
        """Cortex ends. Returns every undo that is under way.

        Offers are closed. What is being made would be seen through by nobody, so it is
        taken back. What was accepted stays, and as long as its time is not over it can
        still be undone after the next start.
        """

        async with self._alone() as memory:
            await self._look_after(memory, Why.STOPPING, *memory)
            return _undos(memory)

    async def begin_again(self) -> None:
        """The last process has ended, however it did. Close what it has left open.

        If this fails, ``close_what_is_over`` does the same a little later. ``what_to_say``
        has the undos for every client that connects.
        """

        async with self._alone() as memory:
            await self._look_after(memory, Why.STOPPING, *memory)

    async def close_what_is_over(self) -> list[InterventionTransaction]:
        """Let everything go on that has been in its state for too long, or lost its consent.

        Offers are closed that nobody took up or can take up any more, and changes nobody
        took back are kept. An approval that was not answered in time is taken back, and so
        is a change whose consent was withdrawn while it could still be undone. An undo that
        nobody has answered for a week is given up. Call it every few seconds, and at once
        after somebody has switched something off or withdrawn their consent. Then ask
        ``what_to_say`` for every client. Returns what has changed, for the surfaces.
        """

        async with self._alone() as memory:
            changed = await self._look_after(memory, None, *memory)
            return [self._for_others(item) for item in changed]

    async def _look_after(
        self, memory: dict[str, InterventionTransaction], why: Why | None, *names: str
    ) -> list[InterventionTransaction]:
        """Let happen to these what has to happen now. Returns those that have changed, unless
        nobody has to remember them any longer."""

        withdrawn = await self._consent.withdrawals()
        changed = []
        for known in [memory[name] for name in names if name in memory]:
            reason = next((r for r in Why if self._holds(r, known, why, withdrawn)), None)
            if reason is not None:
                draft = _copy(known)
                self._settle(draft, reason)
                changed.append(draft)
        await self._commit(memory, *changed)
        return [memory[item.intervention_id] for item in changed if item.intervention_id in memory]

    def _holds(
        self,
        reason: Why,
        known: InterventionTransaction,
        why: Why | None,
        withdrawn: Withdrawals,
    ) -> bool:
        """Whether this is a reason to do something about it, and there is something to do."""

        if settle(known.stage, reason) is Act.LEAVE:
            return False
        if reason is Why.WITHDRAWN:
            over_for = max(0, -(self._time_left(known) or 0))
            return records.lost_its_consent(known, withdrawn, over_for=over_for)
        return reason is why or (reason is Why.OVER and self._is_over(known))

    def _is_over(self, item: InterventionTransaction) -> bool:
        """Whether it has been in its state for as long as that may last."""

        match item.stage:
            case State.APPLYING:
                grant = records.permission(item)
                return (
                    grant is None
                    or grant.boot_id != self._clock.boot_id
                    or records.good_for(grant, self._clock) <= -_ON_ITS_WAY_MS
                )
            case State.RESTORING:
                return self._ages.asked_back(item.restore_history[-1]) >= LONGEST_WAIT_MS
            case _:
                left = self._time_left(item)
                return left is not None and left <= 0

    def _time_left(self, item: InterventionTransaction) -> int | None:
        """How many milliseconds are left to agree to it or, once it is done, to take it back.

        ``None`` in every other state.
        """

        match item.stage:
            case State.PROPOSED | State.DELIVERED:
                return records.time_to_agree(item.manifest, self._clock)
            case State.APPLIED:
                return self._undo_ms - self._ages.accepted(item)
            case _:
                return None

    def _settle(self, draft: InterventionTransaction, why: Why) -> None:
        """Carry out what the rules say should become of it."""

        match settle(draft.stage, why):
            case Act.ABANDON:
                turned_down = why is Why.PUT_AWAY
                self._move(draft, State.ABANDONED, "turned_down" if turned_down else why)
            case Act.KEEP:
                self._move(draft, State.KEPT, why)
            case Act.GIVE_UP:
                self._move(draft, State.RESTORE_FAILED, "nobody has come back to take it back")
            case Act.UNDO:
                self._take_back(draft, _REASONS.get(why, "partial_compensation"), why)

    def _take_back(self, draft: InterventionTransaction, reason: _Reason, because: str) -> None:
        """Write an undo for everything that may stand, or see that there is nothing."""

        actions = records.backwards(draft)
        if not actions:
            if draft.stage in _NOTHING_THERE:
                self._move(draft, _NOTHING_THERE[draft.stage], because)
            return
        logger.info("%s is taken back: %s", draft.intervention_id, because)
        if draft.stage is not State.RESTORING:
            self._move(draft, State.RESTORING, because)
        draft.active_restore = InterventionRestoreCommand(
            intervention_id=draft.intervention_id,
            manifest_sha256=draft.manifest.manifest_sha256,
            reason=reason,
            requested_at_unix_ms=self._clock.unix_ms(),
            requested_at_mono_ns=self._clock.monotonic_ns(),
            boot_id=self._clock.boot_id,
            actions=actions,
        )
        draft.restore_history.append(draft.active_restore)

    # -- telling -----------------------------------------------------------

    async def get_transaction(self, intervention_id: str) -> InterventionTransaction | None:
        async with self._alone() as memory:
            known = memory.get(intervention_id)
            return self._for_others(known) if known else None

    def _for_others(self, item: InterventionTransaction) -> InterventionTransaction:
        """A copy that says until when it is open, by the wall clock as it is set now."""

        told, left = _copy(item), self._time_left(item)
        if left is not None:
            told.open_until_unix_ms = self._clock.unix_ms() + left
        return told

    async def what_to_say(self, client_id: str, *, just_connected: bool = False) -> ToSay:
        """What this client has to be told now.

        Ask when it connects, whichever window or profile it is, and then every few
        seconds. An undo is said again until the client answers, less and less often,
        because nobody can know whether it arrived and could be written down. It counts
        as said when this returns.
        """

        async with self._alone() as memory:
            undos = {
                undo.restore_id: undo
                for known in memory.values()
                if (undo := records.to_undo(known, client_id, self._clock)) is not None
            }
            kept = {
                name: known for name, known in memory.items() if records.is_kept_by(known, client_id)
            }
            due = self._reminders.due(
                client_id, undos=undos, news=kept, just_connected=just_connected
            )
            return ToSay(
                undos=tuple(undo for name, undo in undos.items() if name in due),
                kept=tuple(_copy(known) for name, known in kept.items() if name in due),
            )

    # -- erasing -----------------------------------------------------------

    @asynccontextmanager
    async def forget(
        self, first: int = 0, until: int | None = None
    ) -> AsyncIterator[tuple[str, ...]]:
        """Hold still while somebody erases what is stored, or what was offered between two moments,
        then know nothing of it.

        Nothing is written back from memory: the next question reads the disk, and what is
        not there is forgotten. An undo that waits for somebody is given up with the rest.
        What may stay because of that is what this yields, in sentences for the person.
        """

        async with self._alone() as memory:
            self._memory = None
            yield what_may_stay(
                known for known in memory.values()
                if first <= known.created_at_unix_ms < (until or known.created_at_unix_ms + 1)
            )  # fmt: skip

    # -- inside the lock ---------------------------------------------------

    @asynccontextmanager
    async def _alone(self) -> AsyncIterator[dict[str, InterventionTransaction]]:
        """One at a time, on what the disk says.

        If anything goes wrong in between, a write may have happened or not. So
        the memory is dropped, and the next one reads the disk again.
        """

        async with self._lock:
            try:
                if self._memory is None:
                    journal = await self._store.load()
                    known = journal.transactions
                    await self._consent.go_on_from(records.latest_consent(known.values()))
                    self._ages.remember(known.values(), from_disk=True)
                    self._memory, self.set_aside = known, journal.set_aside
                yield self._memory
            except BaseException:
                self._memory = None
                raise

    async def _commit(
        self,
        memory: dict[str, InterventionTransaction],
        *drafts: InterventionTransaction,
        firm: bool = True,
    ) -> None:
        """Write down what changed, forget what is old, and only then know it.

        Whatever somebody is told afterwards has to be ``firm``. A transaction that
        contradicts itself raises here and is never written.
        """

        changed = {
            draft.intervention_id: InterventionTransaction.model_validate_json(
                draft.model_dump_json()
            )
            for draft in drafts
        }
        ages = self._ages
        forgotten = forgettable(
            [
                (
                    name, item.stage, ages.changed(item),
                    ages.asked_back(item.restore_history[0]) if item.restore_history else None,
                )
                for name, item in {**memory, **changed}.items()
            ],
            keep_ms=self._keep_ms,
            at_most=self._keep_at_most,
        )
        if changed or forgotten:
            await self._store.commit(tuple(changed.values()), forgotten, firm=firm)
        memory.update(changed)
        for name in forgotten:
            del memory[name]
        ages.remember(memory.values())

    def _move(self, draft: InterventionTransaction, target: State, because: str) -> None:
        """Take one step in the life of an offer, and note when and why."""

        check(draft.stage, target)
        at = max(self._clock.unix_ms(), draft.updated_at_unix_ms)
        came_from = InterventionLifecycleState(draft.state)
        draft.transitions.append(self._step(came_from, target, because[:200], at))
        draft.state = InterventionLifecycleState(target)
        if target in CLOSED:
            draft.active_restore = None
        self._touch(draft)

    def _step(
        self, came_from: InterventionLifecycleState | None, target: State, because: str, at: int
    ) -> LifecycleTransition:
        return LifecycleTransition(
            from_state=came_from,
            to_state=InterventionLifecycleState(target),
            reason=because,
            at_unix_ms=at,
            at_mono_ns=self._clock.monotonic_ns(),
            boot_id=self._clock.boot_id,
        )

    def _touch(self, draft: InterventionTransaction) -> None:
        draft.revision += 1
        draft.updated_at_unix_ms = max(draft.updated_at_unix_ms, self._clock.unix_ms())


def _copy(transaction: InterventionTransaction) -> InterventionTransaction:
    return transaction.model_copy(deep=True)


def _under_way(item: InterventionTransaction | None) -> InterventionRestoreCommand | None:
    return item.active_restore if item is not None and item.stage is State.RESTORING else None


def _undos(memory: Mapping[str, InterventionTransaction]) -> list[InterventionRestoreCommand]:
    return [undo for item in memory.values() if (undo := _under_way(item)) is not None]


__all__ = [
    "InterventionTransactionCoordinator",
    "ReceiptAnswer",
    "ToSay",
    "build_action_manifest",
]
