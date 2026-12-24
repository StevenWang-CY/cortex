"""What goes in and out over HTTP."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from cortex.libs.schemas.storage import StorageHealthReport
from cortex.libs.schemas.temporal import DualClockModel


class ShutdownResponse(DualClockModel):
    status: str = "shutting_down"


class KeyProofResponse(BaseModel):
    """Cortex knows the key. What the proof is made over is in ``cortex/libs/auth/greeting.py``."""

    nonce: str = Field(..., description="The number of Cortex")
    listening_ms: int = Field(..., ge=0, description="For how long it has listened there")
    proof: str


class AnotherKeyResponse(DualClockModel):
    """There is another key, and nobody can use the old one any more."""

    sent_away: int = Field(..., ge=0, description="So many programs had come in with the old one")


class DashboardRaiseRequest(BaseModel):
    target: str | None = Field(None, description="May name a page")


class DashboardRaiseResponse(DualClockModel):
    raised: bool = Field(..., description="There is a window")
    target: str | None = None


class HealthResponse(DualClockModel):
    """Whether Cortex is there, and works."""

    status: Literal["healthy", "unhealthy"]
    ready: bool = Field(..., description="Everything has begun")
    version: str
    uptime_seconds: float
    ws_listening: bool = Field(..., description="Programs can connect")
    store_degraded: bool = Field(..., description="Something could not be read or written down")
    storage: StorageHealthReport | None = Field(
        None, description="What /storage/status said last. Nobody looks at the disk for this"
    )


__all__ = [
    "AnotherKeyResponse",
    "DashboardRaiseRequest",
    "DashboardRaiseResponse",
    "HealthResponse",
    "KeyProofResponse",
    "ShutdownResponse",
]
