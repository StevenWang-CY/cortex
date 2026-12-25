"""One press, one permission: what somebody may agree to, and for how long.

Nothing in here waits or is written down. ``transaction.py`` does both, before there is a
command that could be sent.
"""

from __future__ import annotations

from typing import Literal

from countermand.coordinator import State
from countermand.participant import Moment

from cortex.application.clock import Clock
from cortex.libs.schemas.intervention_transaction import (
    ActionAuthorization,
    AuthorizationDenied,
    AuthorizationLedgerEntry,
    AuthorizationState,
    InterventionAuthorizationRequest,
)
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.manifest import PERMISSION_MS
from cortex.services.intervention_engine.records import Transactions, time_to_agree

Denial = Literal[
    "unknown_intervention",
    "manifest_mismatch",
    "action_mismatch",
    "consent_denied",
    "execution_mode_denied",
    "transaction_closed",
    "invalid_request",
]
_PRESS_MAX_AGE_MS = 15_000
_PRESS_MAX_AHEAD_MS = 5_000


def refuse(
    transactions: Transactions,
    request: InterventionAuthorizationRequest,
    policy: ConsentPolicy,
    mode: str,
    clock: Clock,
    now: Moment,
) -> AuthorizationDenied | None:
    """Why this press changes nothing, or ``None`` if it is to be granted."""

    why = _objection(transactions, request, policy, mode, clock, now)
    if why is None:
        return None
    return AuthorizationDenied(
        authorization_request_id=request.authorization_request_id,
        intervention_id=request.intervention_id,
        manifest_sha256=request.manifest_sha256,
        reason_code=why[0],
        detail=why[1],
    )


def _objection(
    transactions: Transactions,
    request: InterventionAuthorizationRequest,
    policy: ConsentPolicy,
    mode: str,
    clock: Clock,
    now: Moment,
) -> tuple[Denial, str] | None:
    known = transactions.get(request.intervention_id)
    if known is None:
        return "unknown_intervention", "nobody here knows this suggestion"
    if known.manifest.manifest_sha256 != request.manifest_sha256:
        return "manifest_mismatch", "this is not what was offered"
    if known.stage is not State.DELIVERED:
        return "transaction_closed", f"it is {known.state}"
    if time_to_agree(known.manifest, clock, now) <= 0:
        return "transaction_closed", "its time is over"
    age = now.wall - request.requested_at_unix_ms
    if not -_PRESS_MAX_AHEAD_MS <= age <= _PRESS_MAX_AGE_MS:
        return "invalid_request", "somebody pressed too long ago, or not yet"
    if mode != "authorized":
        return "execution_mode_denied", "changes are switched off"
    if any(
        entry.authorization.authorization_request_id == request.authorization_request_id
        for item in transactions.values()
        for entry in item.authorizations
    ):
        return "transaction_closed", "this press was used before"
    steps = {step.action_id: step.capability for step in known.manifest.body.actions}
    if steps.keys() != set(request.approved_action_ids):
        return "action_mismatch", "a suggestion is agreed to as a whole"
    forbidden = sorted({kind for kind in steps.values() if not policy.allows(kind)})
    if forbidden:
        return "consent_denied", f"switched off here: {', '.join(forbidden)}"
    return None


def grant(
    request: InterventionAuthorizationRequest,
    *,
    revision: int,
    source_client_id: str | None,
    clock: Clock,
    now: Moment,
) -> AuthorizationLedgerEntry:
    """The permission for this press, used up already.

    ``revision`` is the consent it is given under.
    """

    return AuthorizationLedgerEntry(
        authorization=ActionAuthorization(
            authorization_request_id=request.authorization_request_id,
            intervention_id=request.intervention_id,
            manifest_sha256=request.manifest_sha256,
            authorized_action_ids=request.approved_action_ids,
            consent_revision=revision,
            authorization_kind="user_confirmed",
            source_surface=request.source_surface,
            source_client_id=source_client_id,
            requester_boot_id=request.boot_id,
            issued_at_unix_ms=now.wall,
            issued_at_mono_ns=now.mono,
            expires_at_unix_ms=now.wall + PERMISSION_MS,
            ttl_ms=PERMISSION_MS,
            boot_id=clock.boot_id,
        ),
        state=AuthorizationState.CONSUMED,
        consumed_at_unix_ms=now.wall,
        consumed_at_mono_ns=now.mono,
        state_reason="used before anything was sent",
    )


__all__ = ["grant", "refuse"]
