"""What cannot be true of a stored transaction.

After a crash the daemon acts on nothing but these records, so one that
contradicts itself must never be believed. Each function here yields a sentence
for every contradiction it finds. An intact transaction has none.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Iterator, Mapping
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING

from countermand.coordinator import TRANSITIONS, State

if TYPE_CHECKING:
    from cortex.libs.schemas.intervention_transaction import (
        ActionReceipt,
        InterventionTransaction,
        ManifestAction,
        RestoreAction,
    )

EXECUTOR_OF_CLIENT: Mapping[str, str] = MappingProxyType(
    {
        "chrome": "browser",
        "edge": "browser",
        "browser": "browser",
        "vscode": "editor",
        "editor": "editor",
        "desktop": "desktop",
        "terminal": "terminal",
        "daemon": "daemon",
    }
)
"""Which kind of step a connected program carries out, by its client type."""

UNDER_WAY = frozenset({State.RESTORING, State.RESTORE_FAILED})
"""States in which somebody still owes the answer to an undo."""

OLDER = frozenset({"authorized", "partial"})
"""States of versions up to 0.6, in which a suggestion could be agreed to step by step.
They passed through both within one write. If one was left there all the same, somebody had
agreed and nobody has seen it through, so it is taken for one that is just being made."""

_ONCE_MADE = frozenset(
    {
        ("delivered", "authorized"),
        ("authorized", "applying"),
        ("authorized", "abandoned"),
        ("applying", "partial"),
        ("applied", "authorized"),
        ("partial", "authorized"),
        ("partial", "restoring"),
        ("failed", "authorized"),
        ("failed", "abandoned"),
        ("restoring", "applied"),
        ("restore_failed", "abandoned"),
        # This is what becomes of one that was left there.
        ("authorized", "restoring"),
        ("authorized", "failed"),
        ("partial", "failed"),
    }
)
"""Moves that every released version up to 0.6 could make, and nobody makes any more."""


def contradictions(transaction: InterventionTransaction) -> Iterator[str]:
    """Everything in this record that cannot be true."""

    actions = {action.action_id: action for action in transaction.manifest.body.actions}
    yield from _history(transaction)
    yield from _permissions(transaction, actions)
    yield from _undos(transaction, actions)
    yield from _handed_out(transaction)
    yield from _receipts(transaction, actions)


def _history(transaction: InterventionTransaction) -> Iterator[str]:
    if transaction.manifest.intervention_id != transaction.intervention_id:
        yield "its manifest belongs to another intervention"
    if transaction.updated_at_unix_ms < transaction.created_at_unix_ms:
        yield "it changed before it was created"
    if not transaction.transitions:
        yield "it has no history"
    state: str | None = None
    wall = 0
    for step in transaction.transitions:
        came_from = None if step.from_state is None else _text(step.from_state)
        target = _text(step.to_state)
        if came_from != state:
            yield "its history has a gap"
        elif state is None and target != State.PROPOSED:
            yield "its history does not begin with a proposal"
        elif state is not None and not _can_have_gone(state, target):
            yield f"it cannot have gone from {state} to {target}"
        if step.at_unix_ms < wall:
            yield "its history goes back in time"
        state, wall = target, step.at_unix_ms
    if transaction.transitions and state != _text(transaction.state):
        yield "its state is not the one its history ends with"
    if transaction.updated_at_unix_ms < wall:
        yield "its history goes on after its last change"


def _can_have_gone(state: str, target: str) -> bool:
    return (state, target) in _ONCE_MADE or (
        state not in OLDER and target in TRANSITIONS[State(state)]
    )


def _permissions(
    transaction: InterventionTransaction, actions: Mapping[str, ManifestAction]
) -> Iterator[str]:
    manifest = transaction.manifest
    grants = [entry.authorization for entry in transaction.authorizations]
    if (
        _repeats(grant.authorization_id for grant in grants)
        or _repeats(grant.authorization_request_id for grant in grants)
        or _repeats(grant.nonce for grant in grants)
    ):
        yield "two permissions share one identity"
    if _repeats(step for grant in grants for step in grant.authorized_action_ids):
        yield "a step was permitted twice"
    for entry in transaction.authorizations:
        grant = entry.authorization
        if (
            grant.intervention_id != transaction.intervention_id
            or grant.manifest_sha256 != manifest.manifest_sha256
            or grant.boot_id != manifest.boot_id
            or grant.issued_at_mono_ns < manifest.created_at_mono_ns
            or grant.expires_at_unix_ms > manifest.expires_at_unix_ms
            or not actions.keys() >= set(grant.authorized_action_ids)
        ):
            yield "a permission does not belong to this manifest"
        wall, mono = entry.consumed_at_unix_ms, entry.consumed_at_mono_ns
        if _text(entry.state) != "consumed":
            if wall is not None or mono is not None:
                yield "a permission that was not used says when it was"
        elif wall is None or mono is None:
            yield "a used permission does not say when"
        elif wall < grant.issued_at_unix_ms or mono < grant.issued_at_mono_ns:
            yield "a permission was used before it was given"


def _undos(
    transaction: InterventionTransaction, actions: Mapping[str, ManifestAction]
) -> Iterator[str]:
    granted = _granted(transaction)
    owners = _owners(transaction)
    receipts = {receipt.receipt_id: receipt for receipt in transaction.receipts}
    if _repeats(undo.restore_id for undo in transaction.restore_history):
        yield "two undos share one identity"
    for undo in transaction.restore_history:
        if (
            undo.intervention_id != transaction.intervention_id
            or undo.manifest_sha256 != transaction.manifest.manifest_sha256
        ):
            yield "an undo does not belong to this manifest"
        places = []
        for back in undo.actions:
            action = actions.get(back.action_id)
            grant = back.original_authorization_id
            if (
                action is None
                or back.executor != action.executor
                or back.reverse_capability != action.reverse_capability
                or back.action_id not in granted.get(grant, ())
                or owners.get(grant, {}).get(back.action_id) != back.owner_client_instance_id
            ):
                yield "an undo names a step or somebody who was never asked to make it"
                continue
            places.append(action.ordinal)
            if not _rests_on_a_receipt(back, receipts):
                yield "an undo rests on a receipt that does not say so"
        if places != sorted(places, reverse=True):
            yield "an undo does not go backwards"
    under_way = transaction.active_restore
    if (under_way is not None) != (_text(transaction.state) in UNDER_WAY):
        yield "an undo is under way exactly while it is being taken back"
    if under_way is not None and under_way not in transaction.restore_history:
        yield "the undo under way is not in its history"


def _rests_on_a_receipt(back: RestoreAction, receipts: Mapping[str, ActionReceipt]) -> bool:
    if back.inverse_receipt_id is None:
        return back.inverse_payload_json == "{}"
    receipt = receipts.get(back.inverse_receipt_id)
    return (
        receipt is not None
        and _text(receipt.phase) == "apply"
        and receipt.authorization_id == back.original_authorization_id
        and receipt.action_id == back.action_id
        and receipt.inverse_payload_json == back.inverse_payload_json
    )


def _handed_out(transaction: InterventionTransaction) -> Iterator[str]:
    granted, undos = _granted(transaction), _named_by_undos(transaction)
    if _repeats(binding.command_id for binding in transaction.dispatch_history):
        yield "a command was handed out in two ways"
    for binding in transaction.dispatch_history:
        given = binding.action_client_instance_ids
        if binding.command_id in granted:
            fits = given.keys() == set(granted[binding.command_id])
        else:
            asked = undos.get(binding.command_id, {})
            fits = all(asked.get(step) == client for step, client in given.items())
        if not fits:
            yield "a command was handed to somebody it does not concern"


def _receipts(
    transaction: InterventionTransaction, actions: Mapping[str, ManifestAction]
) -> Iterator[str]:
    granted = _granted(transaction)
    undos = {undo.restore_id: undo for undo in transaction.restore_history}
    owners = _owners(transaction) | _named_by_undos(transaction)
    if _repeats(receipt.receipt_id for receipt in transaction.receipts) or _repeats(
        receipt.idempotency_key for receipt in transaction.receipts
    ):
        yield "two receipts share one identity"
    for receipt in transaction.receipts:
        action = actions.get(receipt.action_id)
        command = receipt.authorization_id
        if _text(receipt.phase) == "apply":
            answers = receipt.action_id in granted.get(command, ())
        else:
            undo = undos.get(command)
            answers = undo is not None and _text(undo.phase) == _text(receipt.phase) and any(
                back.action_id == receipt.action_id for back in undo.actions
            )
        if (
            action is None
            or not answers
            or receipt.intervention_id != transaction.intervention_id
            or receipt.manifest_sha256 != transaction.manifest.manifest_sha256
        ):
            yield "a receipt answers nothing that was asked here"
            continue
        client = receipt.source_client_id
        if (
            client is None
            or owners.get(command, {}).get(receipt.action_id) != client
            or EXECUTOR_OF_CLIENT.get(receipt.source_client_type or "") != action.executor
        ):
            yield "a receipt comes from somebody who was not asked"
        if not receipt.complete:
            yield "a receipt claims what nobody looked at"


# -- small things -------------------------------------------------------------


def _granted(transaction: InterventionTransaction) -> dict[str, tuple[str, ...]]:
    return {
        entry.authorization.authorization_id: entry.authorization.authorized_action_ids
        for entry in transaction.authorizations
    }


def _owners(transaction: InterventionTransaction) -> dict[str, dict[str, str]]:
    return {
        binding.command_id: binding.action_client_instance_ids
        for binding in transaction.dispatch_history
    }


def _named_by_undos(transaction: InterventionTransaction) -> dict[str, dict[str, str]]:
    """Whom each undo asks to take a step back. It says so itself."""

    return {
        undo.restore_id: {back.action_id: back.owner_client_instance_id for back in undo.actions}
        for undo in transaction.restore_history
    }


def _repeats(names: Iterable[Hashable]) -> bool:
    seen = list(names)
    return len(seen) != len(set(seen))


def _text(value: Enum | str) -> str:
    return str(value.value) if isinstance(value, Enum) else value
