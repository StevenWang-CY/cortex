"""What can be asked of the store over HTTP: how it is, a copy of it, and to erase it."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cortex.libs.schemas.temporal import DualClockModel

StorageDeleteScope = Literal["consent", "interventions", "policy", "sessions", "derived", "all"]


class StorageHealthReport(BaseModel):
    """Path-redacted local database health exposed over loopback APIs."""

    model_config = ConfigDict(extra="forbid")

    healthy: bool
    degraded: bool
    backend: Literal["sqlite"] = "sqlite"
    journal_mode: Literal["delete", "unavailable"]
    synchronous: Literal["full", "unsupported", "unavailable"]
    foreign_keys: bool
    schema_version: int = Field(..., ge=0)
    sqlite_version: str
    database_filename: str
    database_bytes: int = Field(..., ge=0)
    pending_operations: int = Field(..., ge=0)
    last_integrity_check_unix_ms: int | None = Field(None, ge=0)
    error_code: str | None = Field(None, max_length=96)
    record_counts: dict[str, int] = Field(default_factory=dict)


class StorageStatusResponse(DualClockModel):
    storage: StorageHealthReport
    retention_days: dict[str, int]


class StorageCopyResponse(DualClockModel):
    """A copy of everything is there, for whoever asked to move it to where it belongs.

    It lies in ``exports`` in the folder where everything is stored. One that nobody has moved
    away goes after an hour.
    """

    filename: str
    bytes_written: int = Field(..., ge=0)


class StorageDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scopes: tuple[StorageDeleteScope, ...]
    confirmation: Literal["DELETE CORTEX DATA"]
    everywhere: bool = Field(
        False,
        description="On every linked Mac. Only for everything. Without it a linked Mac erases what"
        " it has and is linked no longer, for the others keep what it had told them",
    )

    @field_validator("scopes")
    @classmethod
    def _scopes_are_canonical(
        cls,
        value: tuple[StorageDeleteScope, ...],
    ) -> tuple[StorageDeleteScope, ...]:
        if not value:
            raise ValueError("at least one deletion scope is required")
        if len(value) != len(set(value)):
            raise ValueError("deletion scopes must be unique")
        if "all" in value and len(value) != 1:
            raise ValueError("'all' cannot be combined with another scope")
        return value


class DayDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date = Field(description="As it is called on the page Days: it ends at four in the morning")
    confirmation: Literal["DELETE CORTEX DATA"]


class StorageDeleteResponse(DualClockModel):
    deleted_counts: dict[str, int]
    vacuumed: bool
    may_stay: tuple[str, ...] = Field(
        (), description="What may be left outside, in sentences for the person"
    )


__all__ = [
    "DayDeleteRequest",
    "StorageCopyResponse",
    "StorageDeleteRequest",
    "StorageDeleteResponse",
    "StorageHealthReport",
    "StorageStatusResponse",
]
