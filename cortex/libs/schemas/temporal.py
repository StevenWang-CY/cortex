"""When something was, by two clocks at once. See :mod:`cortex.application.clock`."""

from __future__ import annotations

from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cortex.application.clock import SYSTEM_CLOCK, Clock


def said_together(raw: Any, *names: str) -> Any:
    """Two clocks, and the process that one of them belongs to. One of these without the others
    would say something else than was meant. Raises ``ValueError`` then."""

    if isinstance(raw, dict) and 0 < sum(name in raw for name in names) < len(names):
        raise ValueError(f"{', '.join(names)} are said together, or not at all")
    return raw


class DualClockModel(BaseModel):
    """An answer over HTTP that says when it was given: by the clock on the wall, which anybody can
    set, and by the steady one, whose number means something only within the process that
    ``boot_id`` names."""

    model_config = ConfigDict(extra="ignore")

    observed_at_unix_ms: int = Field(default_factory=SYSTEM_CLOCK.unix_ms, ge=0)
    observed_at_mono_ns: int = Field(default_factory=SYSTEM_CLOCK.monotonic_ns, ge=0)
    boot_id: UUID = Field(default_factory=lambda: SYSTEM_CLOCK.boot_id)

    @model_validator(mode="before")
    @classmethod
    def _says_when_or_does_not(cls, raw: Any) -> Any:
        return said_together(raw, "observed_at_unix_ms", "observed_at_mono_ns", "boot_id")

    @classmethod
    def from_clock(cls, clock: Clock, **values: Any) -> Self:
        """An answer of this moment."""

        return cls(
            observed_at_unix_ms=clock.unix_ms(), observed_at_mono_ns=clock.monotonic_ns(),
            boot_id=clock.boot_id, **values,
        )  # fmt: skip


__all__ = ["DualClockModel", "said_together"]
