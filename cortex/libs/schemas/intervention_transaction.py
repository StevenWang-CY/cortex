"""What the daemon, the browser and the editor say to each other about a change.

An :class:`InterventionPlan` is what a person reads. It never allows anything.
Permission to change something is a chain of exact records::

    ActionManifest -> ActionAuthorization -> ActionReceipt

The manifest is encoded once as canonical JSON and named by its SHA-256. An
authorization names that digest and exactly the steps agreed to. A receipt says
what a participant did, and what it saw when it looked afterwards. The records
of one suggestion make up an :class:`InterventionTransaction`, which is what the
daemon keeps.

The rules by which a transaction proceeds are not in here but in
``countermand.coordinator``, which knows nothing about Cortex.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any, Literal
from uuid import UUID, uuid4

from countermand.coordinator import Evidence, Proof, State, weigh
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cortex.libs.schemas.transaction_checks import EXECUTOR_OF_CLIENT, OLDER, contradictions


def _canonical_json(value: object) -> str:
    """The one form of a value that every program hashes alike."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class InterventionLifecycleState(str, Enum):  # noqa: UP042 - TS codegen
    """Where a suggestion stands. ``countermand.coordinator`` says what each state means
    and which may follow it. ``authorized`` and ``partial`` are only found in the histories
    of versions up to 0.6."""

    PROPOSED = "proposed"
    DELIVERED = "delivered"
    AUTHORIZED = "authorized"
    APPLYING = "applying"
    APPLIED = "applied"
    PARTIAL = "partial"
    FAILED = "failed"
    RESTORING = "restoring"
    RESTORED = "restored"
    RESTORE_FAILED = "restore_failed"
    KEPT = "kept"
    ABANDONED = "abandoned"


class AuthorizationState(str, Enum):  # noqa: UP042 - TS codegen
    """Whether a permission was used. The daemon writes it down as consumed
    before it sends anything, so one that is not consumed never left."""

    ISSUED = "issued"
    CONSUMED = "consumed"
    REVOKED = "revoked"
    EXPIRED = "expired"


class ReceiptPhase(str, Enum):  # noqa: UP042 - TS codegen
    """Which command a receipt answers: one to do, one to take back an approval
    that failed as a whole, or any other one to take back."""

    APPLY = "apply"
    COMPENSATE = "compensate"
    RESTORE = "restore"


class ReceiptStatus(str, Enum):  # noqa: UP042 - TS codegen
    """What a participant says of its step."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ALREADY_COMPLETE = "already_complete"


class VerificationStatus(str, Enum):  # noqa: UP042 - TS codegen
    """Whether it looked afterwards, and found it so."""

    VERIFIED = "verified"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


class ManifestAction(BaseModel):
    """One exact change, and the kind of program that makes it.

    The parameters are a JSON *string*, not a dictionary. A dictionary could be
    changed after the digest of the manifest was checked.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    action_id: str = Field(..., min_length=1, max_length=128)
    ordinal: int = Field(..., ge=0, le=31)
    executor: Literal["browser", "editor", "terminal", "desktop", "daemon"]
    capability: str = Field(..., min_length=1, max_length=96)
    parameters_json: str = Field("{}", max_length=32_768)
    reverse_capability: str | None = Field(None, max_length=96)
    workspace_mutation: bool = True
    required_consent_level: int = Field(..., ge=0, le=4)
    source: Literal["planner_command", "suggested_action", "system"]

    @field_validator("parameters_json")
    @classmethod
    def _parameters_are_canonical_object(cls, value: str) -> str:
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("parameters_json must be valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("parameters_json must encode an object")
        try:
            canonical = _canonical_json(decoded)
        except (TypeError, ValueError) as exc:
            raise ValueError("parameters_json contains a non-JSON value") from exc
        if value != canonical:
            raise ValueError("parameters_json must use canonical JSON encoding")
        return value

    @property
    def parameters(self) -> dict[str, Any]:
        """A fresh copy, which nobody can use to change the manifest."""

        return dict(json.loads(self.parameters_json))

    @classmethod
    def from_parameters(
        cls,
        *,
        action_id: str,
        ordinal: int,
        executor: Literal["browser", "editor", "terminal", "desktop", "daemon"],
        capability: str,
        parameters: dict[str, Any] | None,
        reverse_capability: str | None,
        workspace_mutation: bool,
        required_consent_level: int,
        source: Literal["planner_command", "suggested_action", "system"],
    ) -> ManifestAction:
        return cls(
            action_id=action_id,
            ordinal=ordinal,
            executor=executor,
            capability=capability,
            parameters_json=_canonical_json(parameters or {}),
            reverse_capability=reverse_capability,
            workspace_mutation=workspace_mutation,
            required_consent_level=required_consent_level,
            source=source,
        )


class ActionManifestBody(BaseModel):
    """The object that :attr:`ActionManifest.canonical_json` encodes."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    schema_version: Literal["1"] = "1"
    intervention_id: str = Field(..., min_length=1, max_length=128)
    actions: tuple[ManifestAction, ...] = Field(default_factory=tuple, max_length=32)

    @model_validator(mode="after")
    def _unique_action_ids(self) -> ActionManifestBody:
        ids = [action.action_id for action in self.actions]
        if len(ids) != len(set(ids)):
            raise ValueError("manifest action_id values must be unique")
        ordinals = [action.ordinal for action in self.actions]
        if len(ordinals) != len(set(ordinals)):
            raise ValueError("manifest action ordinals must be unique")
        if ordinals != sorted(ordinals):
            raise ValueError("manifest actions must be ordered by ordinal")
        if ordinals != list(range(len(ordinals))):
            raise ValueError("manifest action ordinals must be contiguous from zero")
        return self

    def to_canonical_json(self) -> str:
        return _canonical_json(self.model_dump(mode="json"))


class ActionManifest(BaseModel):
    """Everything one suggestion could change, named by its own digest."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    schema_version: Literal["1"] = "1"
    intervention_id: str = Field(..., min_length=1, max_length=128)
    canonical_json: str = Field(..., min_length=2, max_length=131_072)
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    action_count: int = Field(..., ge=0, le=32)
    created_at_unix_ms: int = Field(..., ge=0)
    created_at_mono_ns: int = Field(..., ge=0)
    expires_at_unix_ms: int = Field(..., ge=0)
    ttl_ms: int = Field(..., ge=1, le=3_600_000)
    boot_id: UUID

    @model_validator(mode="after")
    def _validate_digest_and_body(self) -> ActionManifest:
        if _sha256_text(self.canonical_json) != self.manifest_sha256:
            raise ValueError("manifest_sha256 does not match canonical_json")
        try:
            raw = json.loads(self.canonical_json)
            body = ActionManifestBody.model_validate(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("canonical_json is not a valid action manifest") from exc
        if body.to_canonical_json() != self.canonical_json:
            raise ValueError("canonical_json is not canonical")
        if body.intervention_id != self.intervention_id:
            raise ValueError("manifest intervention_id mismatch")
        if len(body.actions) != self.action_count:
            raise ValueError("manifest action_count mismatch")
        if self.expires_at_unix_ms != self.created_at_unix_ms + self.ttl_ms:
            raise ValueError("manifest expiry must equal creation time plus ttl")
        return self

    @property
    def body(self) -> ActionManifestBody:
        return ActionManifestBody.model_validate_json(self.canonical_json)

    @classmethod
    def create(
        cls,
        *,
        intervention_id: str,
        actions: tuple[ManifestAction, ...] | list[ManifestAction],
        created_at_unix_ms: int,
        created_at_mono_ns: int,
        boot_id: UUID,
        ttl_ms: int = 300_000,
    ) -> ActionManifest:
        body = ActionManifestBody(
            intervention_id=intervention_id,
            actions=tuple(actions),
        )
        canonical = body.to_canonical_json()
        return cls(
            intervention_id=intervention_id,
            canonical_json=canonical,
            manifest_sha256=_sha256_text(canonical),
            action_count=len(body.actions),
            created_at_unix_ms=created_at_unix_ms,
            created_at_mono_ns=created_at_mono_ns,
            expires_at_unix_ms=created_at_unix_ms + ttl_ms,
            ttl_ms=ttl_ms,
            boot_id=boot_id,
        )


class InterventionAuthorizationRequest(BaseModel):
    """A person pressed the button, and this is exactly what it said."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    authorization_request_id: str = Field(..., min_length=1, max_length=128)
    intervention_id: str = Field(..., min_length=1, max_length=128)
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    approved_action_ids: tuple[str, ...] = Field(..., min_length=1, max_length=32)
    source_surface: Literal["browser", "vscode", "desktop", "http"]
    requested_at_unix_ms: int = Field(..., ge=0)
    requested_at_mono_ns: int = Field(..., ge=0)
    boot_id: UUID

    @field_validator("approved_action_ids")
    @classmethod
    def _canonical_action_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not action_id or len(action_id) > 128 for action_id in value):
            raise ValueError("approved_action_ids contains an invalid id")
        canonical = tuple(sorted(set(value)))
        if value != canonical:
            raise ValueError("approved_action_ids must be sorted and unique")
        return value


class ActionAuthorization(BaseModel):
    """Permission to make exactly these steps, once, and soon."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    authorization_id: str = Field(
        default_factory=lambda: f"authz_{uuid4().hex}",
        min_length=1,
        max_length=128,
    )
    authorization_request_id: str = Field(..., min_length=1, max_length=128)
    intervention_id: str = Field(..., min_length=1, max_length=128)
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    authorized_action_ids: tuple[str, ...] = Field(..., min_length=1, max_length=32)
    consent_revision: int = Field(..., ge=0)
    authorization_kind: Literal["user_confirmed", "research_autonomous"]
    source_surface: Literal["browser", "vscode", "desktop", "http", "daemon"]
    source_client_id: str | None = Field(None, max_length=128)
    requester_boot_id: UUID
    issued_at_unix_ms: int = Field(..., ge=0)
    issued_at_mono_ns: int = Field(..., ge=0)
    expires_at_unix_ms: int = Field(..., ge=0)
    ttl_ms: int = Field(..., ge=1, le=300_000)
    boot_id: UUID
    nonce: str = Field(
        default_factory=lambda: uuid4().hex,
        min_length=32,
        max_length=64,
    )

    @model_validator(mode="after")
    def _validate_authorization(self) -> ActionAuthorization:
        canonical = tuple(sorted(set(self.authorized_action_ids)))
        if self.authorized_action_ids != canonical:
            raise ValueError("authorized_action_ids must be sorted and unique")
        if self.expires_at_unix_ms != self.issued_at_unix_ms + self.ttl_ms:
            raise ValueError("authorization expiry must equal issue time plus ttl")
        if (
            self.authorization_kind == "research_autonomous"
            and self.source_surface != "daemon"
        ) or (
            self.authorization_kind == "user_confirmed"
            and self.source_surface == "daemon"
        ):
            raise ValueError("authorization kind and source surface disagree")
        return self


class AuthorizationDenied(BaseModel):
    """Why a press changed nothing."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    authorization_request_id: str
    intervention_id: str
    manifest_sha256: str | None = None
    reason_code: Literal[
        "unknown_intervention",
        "manifest_mismatch",
        "action_mismatch",
        "consent_denied",
        "consent_changed",
        "execution_mode_denied",
        "transaction_closed",
        "invalid_request",
        "no_executor",
    ]
    detail: str = Field("", max_length=500)


class InterventionApplyCommand(BaseModel):
    """Make these changes. Sent only after the permission is on the disk, used."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    manifest: ActionManifest
    authorization: ActionAuthorization
    actions: tuple[ManifestAction, ...] = Field(..., min_length=1, max_length=32)

    @model_validator(mode="after")
    def _exact_subset(self) -> InterventionApplyCommand:
        if self.manifest.intervention_id != self.authorization.intervention_id:
            raise ValueError("authorization intervention mismatch")
        if self.manifest.manifest_sha256 != self.authorization.manifest_sha256:
            raise ValueError("authorization manifest mismatch")
        ids = tuple(sorted(action.action_id for action in self.actions))
        if ids != self.authorization.authorized_action_ids:
            raise ValueError("apply actions do not equal authorized action ids")
        manifest_actions = {action.action_id: action for action in self.manifest.body.actions}
        for action in self.actions:
            if manifest_actions.get(action.action_id) != action:
                raise ValueError("apply action differs from manifest")
        return self


Disposition = Literal["undone", "gone", "left", "nothing"]


class ActionReceipt(BaseModel):
    """What a participant did about one step, and what it saw afterwards."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    receipt_id: str = Field(
        default_factory=lambda: f"rcpt_{uuid4().hex}",
        min_length=1,
        max_length=128,
    )
    intervention_id: str = Field(..., min_length=1, max_length=128)
    authorization_id: str = Field(..., min_length=1, max_length=128)
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    action_id: str = Field(..., min_length=1, max_length=128)
    phase: ReceiptPhase
    attempt: int = Field(1, ge=1, le=100)
    idempotency_key: str = Field(..., min_length=1, max_length=512)
    status: ReceiptStatus
    started_at_unix_ms: int = Field(..., ge=0)
    ended_at_unix_ms: int = Field(..., ge=0)
    started_at_mono_ns: int = Field(..., ge=0)
    ended_at_mono_ns: int = Field(..., ge=0)
    duration_ms: int = Field(..., ge=0)
    boot_id: UUID
    inverse_payload_json: str | None = Field(None, max_length=32_768)
    verification: VerificationStatus
    verification_detail: str = Field("", max_length=500)
    after_fingerprint: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    error_code: str | None = Field(None, max_length=96)
    error_message: str | None = Field(None, max_length=500)
    retryable: bool = False
    source_client_type: str | None = Field(None, max_length=64)
    source_client_id: str | None = Field(None, max_length=128)
    disposition: Disposition | None = Field(
        None,
        description=(
            "How taking a step back ended: undone; gone already; left, because the person "
            "has used it since; or nothing, because there was nothing to take back."
        ),
    )

    @field_validator("inverse_payload_json")
    @classmethod
    def _inverse_is_canonical_object(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("inverse_payload_json must be valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("inverse_payload_json must encode an object")
        if _canonical_json(decoded) != value:
            raise ValueError("inverse_payload_json must be canonical")
        return value

    @model_validator(mode="after")
    def _validate_times_and_outcome(self) -> ActionReceipt:
        if self.ended_at_unix_ms < self.started_at_unix_ms:
            raise ValueError("receipt wall end precedes start")
        if self.ended_at_mono_ns < self.started_at_mono_ns:
            raise ValueError("receipt monotonic end precedes start")
        measured = (self.ended_at_mono_ns - self.started_at_mono_ns) // 1_000_000
        if abs(measured - self.duration_ms) > 1:
            raise ValueError("receipt duration does not match monotonic endpoints")
        if self.worked and self.error_code is not None:
            raise ValueError("successful receipt cannot carry error_code")
        if self.worked and self.verification == VerificationStatus.FAILED:
            raise ValueError("successful receipt cannot report failed verification")
        if not self.worked and not self.error_code:
            raise ValueError("failed receipt requires error_code")
        if not self.worked and self.verification != VerificationStatus.FAILED:
            raise ValueError("failed receipt must report failed verification")
        if self.disposition is not None and not (self.takes_back and self.worked):
            raise ValueError("only an undo that worked can say how it ended")
        expected_idempotency_key = (
            f"{self.authorization_id}:{self.action_id}:"
            f"{self.phase}:{self.attempt}"
        )
        if self.idempotency_key != expected_idempotency_key:
            raise ValueError(
                "idempotency_key must bind authorization, action, phase, and attempt"
            )
        return self

    @property
    def worked(self) -> bool:
        """What it claims. Whether somebody looked is another question."""

        return self.status != ReceiptStatus.FAILED

    @property
    def takes_back(self) -> bool:
        return self.phase != ReceiptPhase.APPLY

    @property
    def complete(self) -> bool:
        """Whether it says what was seen. A success that does not is worth nothing."""

        if not self.worked:
            return self.verification == VerificationStatus.FAILED
        return (
            self.verification == VerificationStatus.VERIFIED
            and self.inverse_payload_json is not None
            and self.after_fingerprint is not None
        )

    @property
    def proof(self) -> Proof:
        """What it proves."""

        note = json.loads(self.inverse_payload_json or "{}")
        return weigh(
            undo=self.takes_back,
            worked=self.worked,
            looked=self.verification == VerificationStatus.VERIFIED,
            nothing=note.get("noEffect") is True,
            perhaps=note.get("cortexEffectMayExist") is True,
        )

    @property
    def evidence(self) -> Evidence:
        """The same, as the rules of the protocol read it."""

        return Evidence(self.action_id, self.authorization_id, self.attempt, self.proof)


class InterventionReceiptBatch(BaseModel):
    """What one participant reports about one command."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    intervention_id: str
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    authorization_id: str
    receipts: tuple[ActionReceipt, ...] = Field(..., min_length=1, max_length=96)

    @model_validator(mode="after")
    def _receipts_match_envelope(self) -> InterventionReceiptBatch:
        ids = [receipt.receipt_id for receipt in self.receipts]
        if len(ids) != len(set(ids)):
            raise ValueError("receipt_id values must be unique within a batch")
        idempotency_keys = [receipt.idempotency_key for receipt in self.receipts]
        if len(idempotency_keys) != len(set(idempotency_keys)):
            raise ValueError(
                "idempotency_key values must be unique within a batch"
            )
        if len({receipt.phase for receipt in self.receipts}) != 1:
            raise ValueError("a receipt batch must contain exactly one phase")
        for receipt in self.receipts:
            if receipt.intervention_id != self.intervention_id:
                raise ValueError("receipt intervention_id mismatch")
            if receipt.manifest_sha256 != self.manifest_sha256:
                raise ValueError("receipt manifest mismatch")
            if receipt.authorization_id != self.authorization_id:
                raise ValueError("receipt authorization mismatch")
        return self


class RestoreAction(BaseModel):
    """One step to take back, and who made it.

    How to undo it is known to the participant alone. ``inverse_payload_json``
    repeats what its receipt said, for participants that keep no journal.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    action_id: str
    executor: Literal["browser", "editor", "terminal", "desktop", "daemon"]
    reverse_capability: str
    inverse_payload_json: str = Field(..., max_length=32_768)
    original_authorization_id: str
    inverse_receipt_id: str | None = Field(None, min_length=1, max_length=128)
    owner_client_instance_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("inverse_payload_json")
    @classmethod
    def _canonical_inverse(cls, value: str) -> str:
        decoded = json.loads(value)
        if not isinstance(decoded, dict) or _canonical_json(decoded) != value:
            raise ValueError("restore inverse payload must be a canonical JSON object")
        return value


class InterventionRestoreCommand(BaseModel):
    """Take these steps back. It never allows anything new."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    restore_id: str = Field(
        default_factory=lambda: f"restore_{uuid4().hex}",
        min_length=1,
        max_length=128,
    )
    intervention_id: str
    manifest_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    reason: Literal[
        "user_undo",
        "dismissed",
        "snoozed",
        "timed_out",
        "natural_recovery",
        "system_cancelled",
        "partial_compensation",
        "startup_recovery",
        "emergency_restore",
    ] = Field(
        ...,
        description=(
            "user_undo: a person wants it back; system_cancelled: the consent for it was "
            "withdrawn; partial_compensation: the approval failed as a whole. The others are "
            "only found in rows of versions up to 0.6."
        ),
    )
    requested_at_unix_ms: int = Field(
        ..., ge=0, description="When somebody wanted it back, by the clock of this Mac."
    )
    requested_at_mono_ns: int = Field(..., ge=0)
    boot_id: UUID
    actions: tuple[RestoreAction, ...] = Field(default_factory=tuple, max_length=32)

    @model_validator(mode="after")
    def _unique_restore_actions(self) -> InterventionRestoreCommand:
        action_ids = [action.action_id for action in self.actions]
        if len(action_ids) != len(set(action_ids)):
            raise ValueError("restore action_id values must be unique")
        return self

    @property
    def phase(self) -> ReceiptPhase:
        """How participants label their answer to it."""

        if self.reason == "partial_compensation":
            return ReceiptPhase.COMPENSATE
        return ReceiptPhase.RESTORE


class AuthorizationLedgerEntry(BaseModel):
    """A permission, and when it was used."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    authorization: ActionAuthorization
    state: AuthorizationState = AuthorizationState.ISSUED
    consumed_at_unix_ms: int | None = Field(None, ge=0)
    consumed_at_mono_ns: int | None = Field(None, ge=0)
    state_reason: str | None = Field(None, max_length=500)


class LifecycleTransition(BaseModel):
    """One move from state to state, and why."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    from_state: InterventionLifecycleState | None
    to_state: InterventionLifecycleState
    reason: str = Field(..., min_length=1, max_length=200)
    at_unix_ms: int = Field(..., ge=0)
    at_mono_ns: int = Field(..., ge=0)
    boot_id: UUID


class ExecutorDispatchBinding(BaseModel):
    """Who was handed each step of a command.

    Every connected surface can see the ids of a transaction, so knowing them
    proves nothing. A receipt counts only from the client written down here
    before the command was sent.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=True)

    command_id: str = Field(..., min_length=1, max_length=128)
    action_client_instance_ids: dict[str, str] = Field(
        ...,
        min_length=1,
        max_length=32,
    )
    bound_at_unix_ms: int = Field(..., ge=0)
    bound_at_mono_ns: int = Field(..., ge=0)
    boot_id: UUID

    @field_validator("action_client_instance_ids")
    @classmethod
    def _nonempty_client_instance_ids(
        cls,
        value: dict[str, str],
    ) -> dict[str, str]:
        if any(
            not action_id
            or len(action_id) > 128
            or not client_id
            or len(client_id) > 128
            for action_id, client_id in value.items()
        ):
            raise ValueError(
                "dispatch action/client identities must be non-empty and bounded"
            )
        return value


class InterventionTransaction(BaseModel):
    """Everything that was ever agreed, sent and heard about one suggestion."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    intervention_id: str
    manifest: ActionManifest
    state: InterventionLifecycleState = InterventionLifecycleState.PROPOSED
    revision: int = Field(0, ge=0)
    authorizations: list[AuthorizationLedgerEntry] = Field(default_factory=list)
    receipts: list[ActionReceipt] = Field(default_factory=list)
    consent_evidence_receipt_ids: list[str] = Field(
        default_factory=list,
        description="From which receipts versions up to 0.6 learned something. Nobody reads it.",
    )
    transitions: list[LifecycleTransition] = Field(default_factory=list)
    dispatch_history: list[ExecutorDispatchBinding] = Field(default_factory=list)
    active_restore: InterventionRestoreCommand | None = None
    restore_history: list[InterventionRestoreCommand] = Field(default_factory=list)
    created_at_unix_ms: int = Field(..., ge=0)
    updated_at_unix_ms: int = Field(..., ge=0)
    open_until_unix_ms: int | None = Field(
        None,
        ge=0,
        description=(
            "Until when somebody can agree to it, or, once it is done, take it back with one "
            "press, by the clock as it is set at the moment. It is filled in for whoever asks, "
            "and never stored."
        ),
    )

    @model_validator(mode="after")
    def _cannot_contradict_itself(self) -> InterventionTransaction:
        for contradiction in contradictions(self):
            raise ValueError(f"transaction is inconsistent: {contradiction}")
        return self

    @property
    def stage(self) -> State:
        """Where it stands, as the rules of the protocol name it."""

        return State.APPLYING if self.state in OLDER else State(self.state)

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        """What all receipts prove, in the order in which they came."""

        return tuple(receipt.evidence for receipt in self.receipts)


class InterventionTransactionJournal(BaseModel):
    """All transactions the daemon remembers, by intervention."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    schema_version: Literal["1"] = "1"
    transactions: dict[str, InterventionTransaction] = Field(default_factory=dict)
    set_aside: int = Field(
        0, ge=0, description="How many more there are that contradict themselves, or were altered."
    )

    @model_validator(mode="after")
    def _transaction_keys_match(self) -> InterventionTransactionJournal:
        if any(
            key != transaction.intervention_id
            for key, transaction in self.transactions.items()
        ):
            raise ValueError("transaction journal key mismatch")
        return self


def manifest_suggestion_matches(
    manifest: ActionManifest,
    candidate: object,
) -> bool:
    """Whether what was on the screen is what the manifest would do.

    A press means something only if label, target and reason were the ones in the
    manifest. The id alone could belong to a stale or altered copy.
    """

    from cortex.libs.schemas.intervention import SuggestedAction

    try:
        displayed = SuggestedAction.model_validate(candidate)
        action = next(
            item
            for item in manifest.body.actions
            if item.action_id == displayed.action_id
            and item.source == "suggested_action"
        )
        embedded = SuggestedAction.model_validate(
            action.parameters.get("suggested_action")
        )
    except (StopIteration, TypeError, ValueError):
        return False
    return embedded == displayed


__all__ = [
    "ActionAuthorization",
    "ActionManifest",
    "ActionManifestBody",
    "ActionReceipt",
    "AuthorizationDenied",
    "AuthorizationLedgerEntry",
    "AuthorizationState",
    "Disposition",
    "EXECUTOR_OF_CLIENT",
    "ExecutorDispatchBinding",
    "InterventionApplyCommand",
    "InterventionAuthorizationRequest",
    "InterventionLifecycleState",
    "InterventionReceiptBatch",
    "InterventionRestoreCommand",
    "InterventionTransaction",
    "InterventionTransactionJournal",
    "LifecycleTransition",
    "ManifestAction",
    "manifest_suggestion_matches",
    "ReceiptPhase",
    "ReceiptStatus",
    "RestoreAction",
    "VerificationStatus",
]
