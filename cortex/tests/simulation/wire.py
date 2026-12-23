"""Between the desk's messages and ``countermand``, as the extensions do it.

The twin of ``cortex/apps/shared/src/wire/receipts.ts``. The stories in
``contracts/participant`` hold the two to the same behaviour.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.journal import Entry, Permission, Place
from countermand.participant import (
    Do,
    Failure,
    Gone,
    Left,
    Made,
    Moment,
    Nothing,
    Report,
    Step,
    Stuck,
    Undo,
    Undone,
    Unsure,
    Verified,
)

from cortex.libs.schemas.intervention_transaction import (
    ActionReceipt,
    InterventionApplyCommand,
    InterventionReceiptBatch,
    InterventionRestoreCommand,
)

LONGEST_PERMISSION_MS = 300_000
LONGEST_DETAIL = 500
ASKED_FOR = frozenset({"user_undo", "emergency_restore"})
"""The reasons to undo that are the person's own. Closing a card is not one."""
_NO_BOOT = UUID(int=0)


def step_of(intervention_id: str, action_id: str) -> str:
    """A step's name. The first colon ends the intervention, which has none."""

    return f"{intervention_id}:{action_id}"


def read_do(command: InterventionApplyCommand, executor: str) -> Do:
    """Its schema has checked the digests. What a coordinator allows itself is no permission."""

    grant = command.authorization
    if grant.authorization_kind != "user_confirmed":
        raise ValueError("no person has agreed to this")
    return Do(
        place=Place(str(grant.boot_id), grant.issued_at_mono_ns),
        revision=grant.consent_revision,
        let_go_after=LET_GO_AFTER_MS,
        steps=tuple(
            Step(
                step_of(grant.intervention_id, action.action_id),
                grant.authorization_id,
                grant.manifest_sha256,
                grant.expires_at_unix_ms,
                action,
            )
            for action in command.actions
            if action.executor == executor
        ),
    )


def read_undo(command: InterventionRestoreCommand, instance: str) -> Undo:
    """What to undo comes from the journal; the command only names the steps."""

    return Undo(
        id=command.restore_id,
        why=command.reason,
        asked=command.reason in ASKED_FOR,
        since=command.requested_at_unix_ms,
        place=Place(str(command.boot_id), command.requested_at_mono_ns),
        steps=tuple(
            Permission(
                step_of(command.intervention_id, action.action_id),
                action.original_authorization_id,
                command.manifest_sha256,
                # It was given before this was asked, so it ends within this time.
                command.requested_at_unix_ms + LONGEST_PERMISSION_MS,
            )
            for action in command.actions
            if action.owner_client_instance_id == instance
        ),
    )


def word_receipt(report: Report, *, boot_id: UUID, now: Moment, receipt_id: str) -> dict[str, Any]:
    """Word one report as the receipt the coordinator expects."""

    intervention, _, action = report.step.step.partition(":")
    phase = "apply" if report.why is None else "restore"
    if report.why == "partial_compensation":
        phase = "compensate"
    outcome = report.outcome
    key = f"{report.to}:{action}:{phase}:{report.number}"
    if report.since is None:
        # Nothing will remember this one. No clock and no chance may go into it.
        boot_id, receipt_id = _NO_BOOT, f"rcpt_{_sha256(key)[:32]}"
        start = end = Moment(0, 0)
    else:
        start = report.since
        end = Moment(max(start.wall, now.wall), max(start.mono, now.mono))
    status, inverse = "already_complete", {"noEffect": True}
    if isinstance(outcome, Failure):
        status = "failed"
    elif isinstance(outcome, Made | Undone):
        status = "succeeded"
    if isinstance(outcome, Made | Stuck):
        inverse = {}
    elif isinstance(outcome, Unsure):
        inverse = {"cortexEffectMayExist": True}
    failed = outcome if isinstance(outcome, Failure) else None
    ended = isinstance(outcome, Undone | Gone | Nothing | Left)
    # The daemon repeats this to say which report it has, so there has to be something.
    detail = _short(outcome.detail) or (failed.code if failed else type(outcome).__name__.lower())
    return ActionReceipt(
        receipt_id=receipt_id,
        intervention_id=intervention,
        authorization_id=report.to,
        manifest_sha256=report.step.digest,
        action_id=action,
        phase=phase,
        attempt=report.number,
        idempotency_key=key,
        status=status,
        started_at_unix_ms=start.wall,
        ended_at_unix_ms=end.wall,
        started_at_mono_ns=start.mono,
        ended_at_mono_ns=end.mono,
        duration_ms=(end.mono - start.mono) // 1_000_000,
        boot_id=boot_id,
        inverse_payload_json=json.dumps(inverse, separators=(",", ":")),
        verification="failed" if failed else "verified",
        verification_detail=detail,
        after_fingerprint=_sha256(_canonical(outcome.seen))
        if isinstance(outcome, Verified)
        else None,
        error_code=failed.code if failed else None,
        error_message=detail if failed else None,
        retryable=isinstance(outcome, Stuck | Unsure),
        disposition=type(outcome).__name__.lower() if ended else None,
    ).model_dump(mode="json")


def batch_of(receipt: Mapping[str, Any]) -> InterventionReceiptBatch:
    return InterventionReceiptBatch.model_validate(
        {
            "intervention_id": receipt["intervention_id"],
            "manifest_sha256": receipt["manifest_sha256"],
            "authorization_id": receipt["authorization_id"],
            "receipts": [receipt],
        }
    )


def state_frame(batch: InterventionReceiptBatch, state: str) -> dict[str, Any]:
    """What the daemon tells every surface once these receipts are stored."""

    return {
        "intervention_id": batch.intervention_id,
        "authorization_id": batch.authorization_id,
        "manifest_sha256": batch.manifest_sha256,
        "state": state,
        "receipt_results": [
            {
                "receipt_id": receipt.receipt_id,
                "action_id": receipt.action_id,
                "status": str(getattr(receipt.status, "value", receipt.status)),
                "detail": receipt.verification_detail or receipt.error_message or receipt.error_code or "",
            }
            for receipt in batch.receipts
        ],
    }


def confirmed(state: Mapping[str, Any], entries: Iterable[Entry]) -> list[tuple[str, int]]:
    """Which reports a state frame confirms: those it lists.

    Naming the same command is not enough. An answer to the first attempt must
    not silence the second.
    """

    listed = {line["receipt_id"] for line in state["receipt_results"]}
    return [
        (entry.step, entry.said)
        for entry in entries
        if entry.word is not None and not entry.heard and entry.word.body["receipt_id"] in listed
    ]


def released(state: Mapping[str, Any], entries: Iterable[Entry]) -> list[str]:
    """Which steps are kept for good, once the coordinator says ``kept``."""

    if state["state"] != "kept":
        return []
    prefix = step_of(state["intervention_id"], "")
    return [
        entry.step
        for entry in entries
        if entry.step.startswith(prefix) and entry.digest == state["manifest_sha256"]
    ]


def _short(text: str) -> str:
    """The daemon takes no longer text than this, and none with half a character in it."""

    return re.sub("[\ud800-\udfff]", "\ufffd", text[:LONGEST_DETAIL])


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
