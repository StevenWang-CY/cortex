"""What goes in and out over HTTP."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from cortex.libs.schemas.storage import StorageHealthReport
from cortex.libs.schemas.temporal import DualClockModel


class ShutdownResponse(DualClockModel):
    status: str = "shutting_down"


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
    "DashboardRaiseRequest",
    "DashboardRaiseResponse",
    "HealthResponse",
    "ShutdownResponse",
]
