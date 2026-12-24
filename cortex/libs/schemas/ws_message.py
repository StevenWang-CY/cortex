"""The envelope of every message between Cortex and its clients, and the small payloads.

Whatever has a document or a model of its own is in ``views.py``,
``intervention_transaction.py`` and ``context.py``.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.temporal import LEGACY_BOOT_ID
from cortex.libs.schemas.ws_message_types import MessageType


class WSMessage(BaseModel):
    """One message. ``type`` says what it is about, and ``payload`` what it says."""

    # A key nobody here knows was written by a newer version, and is left alone.
    model_config = ConfigDict(use_enum_values=True, extra="ignore", validate_assignment=True)

    type: MessageType = Field(
        ..., description="What it is about; see ``MessageType``."
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Message-specific JSON-serialisable payload.",
    )
    schema_version: str = Field(
        "2.0",
        pattern=r"^\d+\.\d+$",
        description="Envelope schema version. Legacy decoded frames are 1.0.",
    )
    protocol_version: str = Field(
        "2.0",
        pattern=r"^\d+\.\d+$",
        description="Negotiated transport protocol version.",
    )
    event_id: UUID = Field(
        default_factory=uuid4,
        description="Globally unique event identity used for idempotency.",
    )
    sent_at_unix_ms: int = Field(
        default_factory=SYSTEM_CLOCK.unix_ms,
        ge=0,
        description="UTC Unix epoch milliseconds for persistence and display.",
    )
    sent_at_mono_ns: int = Field(
        default_factory=SYSTEM_CLOCK.monotonic_ns,
        ge=0,
        description="Producer-local monotonic nanoseconds for elapsed ordering.",
    )
    boot_id: UUID = Field(
        default_factory=lambda: SYSTEM_CLOCK.boot_id,
        description="Producer clock domain; monotonic values compare only within it.",
    )
    timestamp: float | None = Field(
        None,
        deprecated=True,
        description=(
            "Deprecated v1 compatibility mirror of sent_at_unix_ms in UTC "
            "Unix seconds. Never use for elapsed-time decisions."
        ),
    )
    sequence: int = Field(
        default=0,
        description="Counts what the sender has said. A lower number is an older message.",
    )
    correlation_id: str | None = Field(
        default=None,
        description="Names a question. Its answer has the same one.",
    )
    causation_id: str | None = Field(
        default=None,
        description="Event ID or command ID that directly caused this event.",
    )
    target_client_types: list[str] | None = Field(
        default=None,
        description=(
            "If set, only clients whose ``client_type`` appears in this "
            "list receive the message. None = broadcast to all."
        ),
    )
    source_client_type: str | None = Field(
        default=None,
        description=(
            "Producer's identity (``daemon``, ``chrome``, ``desktop``, "
            "``vscode``). Receivers can route on this without parsing the "
            "payload."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_time(cls, raw: Any) -> Any:
        """Read messages of version 1 too, which said when they were sent in seconds.

        Nobody knows what the steady clock showed then. So it gets the time zero of a start
        that never was, instead of one that could be compared with anything.
        """

        if not isinstance(raw, dict):
            return raw
        values = dict(raw)
        time_keys = ("sent_at_unix_ms", "sent_at_mono_ns", "boot_id")
        supplied = tuple(key in values for key in time_keys)
        if any(supplied) and not all(supplied):
            raise ValueError(
                "sent_at_unix_ms, sent_at_mono_ns, and boot_id must be supplied together"
            )
        has_v2_time = all(supplied)
        legacy = values.get("timestamp")
        if not has_v2_time and legacy is not None:
            values.setdefault("schema_version", "1.0")
            values.setdefault("protocol_version", "1.0")
            values["sent_at_unix_ms"] = max(0, int(float(legacy) * 1000))
            values["sent_at_mono_ns"] = 0
            values["boot_id"] = LEGACY_BOOT_ID
        elif not has_v2_time:
            values["sent_at_unix_ms"] = SYSTEM_CLOCK.unix_ms()
            values["sent_at_mono_ns"] = SYSTEM_CLOCK.monotonic_ns()
            values["boot_id"] = SYSTEM_CLOCK.boot_id
        if values.get("timestamp") is None:
            values["timestamp"] = int(values["sent_at_unix_ms"]) / 1000.0
        return values

    @classmethod
    def from_clock(
        cls,
        *,
        clock: Clock,
        type: MessageType | str,
        payload: dict[str, Any] | None = None,
        sequence: int = 0,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        target_client_types: list[str] | None = None,
        source_client_type: str | None = None,
        protocol_version: str = "2.0",
        event_id: UUID | None = None,
    ) -> WSMessage:
        """A message of this moment."""

        unix_ms = clock.unix_ms()
        canonical_type = type if isinstance(type, MessageType) else MessageType(type)
        return cls(
            type=canonical_type,
            payload=payload or {},
            schema_version="2.0",
            protocol_version=protocol_version,
            event_id=event_id or uuid4(),
            sent_at_unix_ms=unix_ms,
            sent_at_mono_ns=clock.monotonic_ns(),
            boot_id=clock.boot_id,
            timestamp=unix_ms / 1000.0,
            sequence=sequence,
            correlation_id=correlation_id,
            causation_id=causation_id,
            target_client_types=target_client_types,
            source_client_type=source_client_type,
        )

    def to_json(self) -> str:
        return self.model_dump_json()

    @classmethod
    def from_json(cls, data: str) -> WSMessage:
        return cls.model_validate_json(data)


# -- small payloads ---------------------------------------------------------


class Identify(BaseModel):
    """Who a client is."""

    client_type: Literal["desktop", "chrome", "edge", "vscode"]
    client_instance_id: str = Field(
        ...,
        pattern=r"^[A-Za-z0-9._:-]{8,128}$",
        description="Names this browser profile or editor window, also after a restart",
    )
    program: str | None = Field(
        None,
        max_length=40,
        description="Which one of its kind it is, as it calls itself, if there are several:"
        " 'Cursor', 'VSCodium'",
    )


class Forgotten(BaseModel):
    """The answer to ``FORGET_EVERYTHING``, and to ``FORGET_FOCUS``."""

    forgotten: bool = Field(..., description="Nothing of it is kept here any more")


class GoalSet(BaseModel):
    title: str = Field(..., max_length=2_000, description="In their own words. Empty: no goal")


class SettingsSync(BaseModel):
    """What of the settings concerns every client."""

    execution_mode: Literal["suggest_only", "authorized"]
    minimum_consent_revision: int = Field(
        ..., ge=0, description="No permission given under an earlier revision is good any more"
    )
    new_tab_page: bool | None = Field(
        None, description="Whether Cortex draws new tabs. Null until somebody has chosen"
    )


class ReceiptResult(BaseModel):
    """One report, as it was written down."""

    receipt_id: str
    action_id: str
    status: str
    detail: str = ""


class TransactionState(BaseModel):
    """Where a suggestion stands, to whoever carries it out."""

    intervention_id: str
    manifest_sha256: str
    state: str = Field(..., description="'kept': it stays for good, and can be forgotten")
    authorization_id: str | None = Field(
        None, description="The command that the reports answer. Missing if there are none"
    )
    receipt_results: list[ReceiptResult] = Field(default_factory=list)


class ReceiptRejected(BaseModel):
    """Reports that were not taken."""

    receipt_ids: list[str]
    reason: str
    final: bool = Field(..., description="It makes no sense to send them again")


__all__ = [
    "Forgotten",
    "GoalSet",
    "Identify",
    "ReceiptRejected",
    "ReceiptResult",
    "SettingsSync",
    "TransactionState",
    "WSMessage",
]
