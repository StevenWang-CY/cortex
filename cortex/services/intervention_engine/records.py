"""Reading a stored transaction. Nothing in here changes one, or waits for anything.

The rules of the protocol speak of steps, commands and whoever was handed them. These
functions find them in Cortex's records, and word the answers as records again.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from countermand import coordinator as rules
from countermand.coordinator import (
    AFTER_AN_ANSWER_MS,
    State,
    balance,
    still_asked,
    time_left,
)
from countermand.participant import Moment

from cortex.application.clock import Clock
from cortex.libs.schemas.intervention_transaction import (
    ActionAuthorization,
    ActionManifest,
    ActionReceipt,
    InterventionRestoreCommand,
    InterventionTransaction,
    RestoreAction,
)
from cortex.libs.schemas.transaction_checks import contradictions
from cortex.services.consent.ladder import Withdrawals
from cortex.services.intervention_engine.manifest import PERMISSION_MS

Transactions = Mapping[str, InterventionTransaction]


# -- how long something lasts ------------------------------------------------


def good_for(
    signed: ActionManifest | ActionAuthorization, clock: Clock, now: Moment | None = None
) -> int:
    """How many milliseconds are left of a manifest or a permission.

    ``now`` is for whoever has read the clock already and must not read it twice.
    """

    if isinstance(signed, ActionManifest):
        began = Moment(signed.created_at_unix_ms, signed.created_at_mono_ns)
    else:
        began = Moment(signed.issued_at_unix_ms, signed.issued_at_mono_ns)
    return _left(signed.boot_id, began, signed.ttl_ms, clock, now)


def time_to_agree(manifest: ActionManifest, clock: Clock, now: Moment | None = None) -> int:
    """How long an offer can still be agreed to. It ends while there is time to do it."""

    return good_for(manifest, clock, now) - PERMISSION_MS


def _left(
    boot_id: UUID, began: Moment, lasts: int, clock: Clock, now: Moment | None = None
) -> int:
    """What is left of something that ends with the process it began in."""

    if boot_id != clock.boot_id:
        return 0
    now = now or Moment(clock.unix_ms(), clock.monotonic_ns())
    return time_left(ends=began.wall + lasts, lasts=lasts, since=began, now=now)


# -- commands ----------------------------------------------------------------


def belongs_to(transactions: Transactions, command_id: str) -> InterventionTransaction:
    """The transaction a permission or an undo belongs to. Raises if there is none."""

    for item in transactions.values():
        if command_id in _permitted(item) or undo_named(item, command_id) is not None:
            return item
    raise ValueError(f"nobody here knows the command {command_id}")


def undo_named(
    transaction: InterventionTransaction, command_id: str
) -> InterventionRestoreCommand | None:
    return next((u for u in transaction.restore_history if u.restore_id == command_id), None)


def permission(transaction: InterventionTransaction) -> ActionAuthorization | None:
    """What was agreed to, if anything was."""

    return transaction.authorizations[-1].authorization if transaction.authorizations else None


def handed_out(transaction: InterventionTransaction) -> dict[str, str]:
    """The client that was handed each step to make."""

    permitted = _permitted(transaction)
    return {
        step: client
        for binding in transaction.dispatch_history
        if binding.command_id in permitted
        for step, client in binding.action_client_instance_ids.items()
    }


def asked_last(transaction: InterventionTransaction) -> tuple[str, tuple[str, ...]]:
    """The command that was given last and what it is about. Nothing, if it is all over."""

    undo, grant = transaction.active_restore, permission(transaction)
    if undo is not None:
        return undo.restore_id, tuple(back.action_id for back in undo.actions)
    if grant is not None and transaction.stage is State.APPLYING:
        return grant.authorization_id, grant.authorized_action_ids
    return "", ()


def _permitted(transaction: InterventionTransaction) -> dict[str, tuple[str, ...]]:
    """The steps of every permission. Rows of versions up to 0.6 may have several."""

    return {
        entry.authorization.authorization_id: entry.authorization.authorized_action_ids
        for entry in transaction.authorizations
    }


# -- what is there -----------------------------------------------------------


def may_stand(transaction: InterventionTransaction) -> frozenset[str]:
    """Every step that has to be taken back so that nothing is left."""

    return rules.may_stand(transaction.evidence, handed_out(transaction))


def backwards(transaction: InterventionTransaction) -> tuple[RestoreAction, ...]:
    """How to take all of that back, the last step first, each by whoever was handed it."""

    wanted, makers = may_stand(transaction), handed_out(transaction)
    grants = {step: name for name, steps in _permitted(transaction).items() for step in steps}
    receipts = {(r.authorization_id, r.action_id, r.attempt): r for r in transaction.receipts}
    stands = balance(transaction.evidence)
    actions = []
    for step in reversed(transaction.manifest.body.actions):
        name = step.action_id
        if name not in wanted:
            continue
        made = stands.made.get(name) or stands.unsure.get(name)
        receipt = receipts[made.to, name, made.number] if made else None
        actions.append(
            RestoreAction(
                action_id=name,
                executor=step.executor,
                reverse_capability=step.reverse_capability or "",
                inverse_payload_json=(receipt.inverse_payload_json if receipt else None) or "{}",
                original_authorization_id=grants[name],
                inverse_receipt_id=receipt.receipt_id if receipt else None,
                owner_client_instance_id=makers[name],
            )
        )
    return tuple(actions)


def to_undo(
    transaction: InterventionTransaction, client_id: str, clock: Clock
) -> InterventionRestoreCommand | None:
    """The undo that is under way, with the steps this client still has to be asked for.

    ``None`` if there are none. Everybody hears of their own steps only.
    """

    undo = transaction.active_restore
    if undo is None:
        return None
    asked = Moment(undo.requested_at_unix_ms, undo.requested_at_mono_ns)
    steps = still_asked(
        {back.action_id for back in undo.actions if back.owner_client_instance_id == client_id},
        transaction.evidence,
        to=undo.restore_id,
        left=_left(undo.boot_id, asked, AFTER_AN_ANSWER_MS, clock),
    )
    actions = tuple(back for back in undo.actions if back.action_id in steps)
    return undo.model_copy(update={"actions": actions}) if actions else None


def is_kept_by(transaction: InterventionTransaction, client_id: str) -> bool:
    """Whether it stays for good, and this client has made something of it."""

    return transaction.stage is State.KEPT and client_id in handed_out(transaction).values()


# -- consent -----------------------------------------------------------------


def lost_its_consent(
    transaction: InterventionTransaction, withdrawn: Withdrawals, *, over_for: int = 0
) -> bool:
    """Whether the consent for any kind of step in it is gone. It counts as a whole.

    Nobody can agree to an offer any more if one of them is switched off. After somebody has
    agreed, it is gone if they took it back since. ``over_for`` says for how many
    milliseconds the change could not be undone any more: whoever takes their consent back
    later than that comes too late.
    """

    kinds = {step.action_id: step.capability for step in transaction.manifest.body.actions}
    if not transaction.authorizations:
        return not withdrawn.switched_off.isdisjoint(kinds.values())
    return any(
        withdrawn.since(kinds[step], entry.authorization.consent_revision, ago=over_for)
        for entry in transaction.authorizations
        for step in entry.authorization.authorized_action_ids
    )


def latest_consent(transactions: Iterable[InterventionTransaction]) -> int:
    """The highest revision under which anything in here was agreed to."""

    return max(
        (
            entry.authorization.consent_revision
            for item in transactions
            for entry in item.authorizations
        ),
        default=0,
    )


# -- receipts ----------------------------------------------------------------


def news(known: InterventionTransaction, receipts: Iterable[ActionReceipt]) -> list[ActionReceipt]:
    """Those whose number was not used before. The first word with a number stands."""

    ids = {receipt.receipt_id for receipt in known.receipts}
    keys = {receipt.idempotency_key for receipt in known.receipts}
    return [r for r in receipts if r.receipt_id not in ids and r.idempotency_key not in keys]


def objection(
    transactions: Transactions, draft: InterventionTransaction, fresh: Sequence[ActionReceipt]
) -> str | None:
    """Why these receipts cannot be true, if so. ``draft`` holds them already.

    A receipt that nobody asked for, or that comes from somebody else, or claims
    what nobody looked at, puts the transaction in contradiction with itself.
    """

    ids = {receipt.receipt_id for receipt in fresh}
    if any(
        receipt.receipt_id in ids
        for name, item in transactions.items()
        if name != draft.intervention_id
        for receipt in item.receipts
    ):
        return "a receipt belongs to another suggestion"
    return next(contradictions(draft), None)
