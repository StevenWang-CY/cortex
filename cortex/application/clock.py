"""Explicit dual-clock port and deadline arithmetic.

Wall time is for persistence/display. Monotonic time is for elapsed-time
decisions, and may only be compared inside one :attr:`Clock.boot_id` domain.
Keeping those rules here prevents individual services from inventing unsafe
fallbacks when the wall clock moves or the process restarts.

Continuous time is monotonic time that also counts sleep. The difference
matters on a laptop: ``time.monotonic()`` is ``mach_absolute_time()`` on
macOS and stands still while the lid is closed. A lease measured with it still
looks fresh after a night in a bag, so anything another machine relies on must
use :meth:`Clock.continuous_ns`.
"""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Final, Protocol, runtime_checkable
from uuid import UUID, uuid4

_PROCESS_BOOT_ID = uuid4()

# The clock that keeps counting through sleep has a different name on every
# platform: CLOCK_BOOTTIME on Linux, and CLOCK_MONOTONIC_RAW on macOS, where
# it reads mach_continuous_time().
_CONTINUOUS_CLOCK_ID: Final[int | None] = getattr(
    time, "CLOCK_BOOTTIME", getattr(time, "CLOCK_MONOTONIC_RAW", None)
)


@runtime_checkable
class Clock(Protocol):
    """Clock capabilities permitted in migrated domain services."""

    def unix_ms(self) -> int:
        """Return UTC Unix epoch milliseconds for wire and persistence."""

    def monotonic_ns(self) -> int:
        """Return process-local monotonic nanoseconds for elapsed time."""

    def continuous_ns(self) -> int:
        """Return monotonic nanoseconds that keep counting during sleep."""

    @property
    def boot_id(self) -> UUID:
        """Identify the process boot domain of monotonic timestamps."""

    @property
    def machine_boot(self) -> str:
        """Name this start of the computer, to which :meth:`continuous_ns` belongs.

        A process that begins anew finds the same name and the same clock, so what was
        kept by it still means something. Empty if nobody can tell.
        """


@dataclass(frozen=True, slots=True)
class SystemClock:
    """Production clock; all instances share one process boot identifier."""

    @property
    def boot_id(self) -> UUID:
        return _PROCESS_BOOT_ID

    @property
    def machine_boot(self) -> str:
        return _machine_boot()

    def unix_ms(self) -> int:
        return time.time_ns() // 1_000_000

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()

    def continuous_ns(self) -> int:
        if _CONTINUOUS_CLOCK_ID is None:
            return time.monotonic_ns()
        return time.clock_gettime_ns(_CONTINUOUS_CLOCK_ID)


@dataclass(slots=True)
class FakeClock:
    """Independently controlled wall/monotonic clock for deterministic tests."""

    wall_unix_ms: int = 0
    mono_ns: int = 0
    _boot_id: UUID = field(default_factory=uuid4)
    slept_ns: int = 0
    _machine_boot: str = field(default_factory=lambda: str(uuid4()))

    def __post_init__(self) -> None:
        if self.wall_unix_ms < 0 or self.mono_ns < 0 or self.slept_ns < 0:
            raise ValueError("fake clock values must be non-negative")

    @property
    def boot_id(self) -> UUID:
        return self._boot_id

    @property
    def machine_boot(self) -> str:
        return self._machine_boot

    def unix_ms(self) -> int:
        return self.wall_unix_ms

    def monotonic_ns(self) -> int:
        return self.mono_ns

    def continuous_ns(self) -> int:
        return self.mono_ns + self.slept_ns

    def advance(self, *, wall_ms: int = 0, monotonic_ns: int = 0) -> None:
        """Advance either clock; negative movement is forbidden here."""

        if wall_ms < 0 or monotonic_ns < 0:
            raise ValueError("advance deltas must be non-negative")
        self.wall_unix_ms += wall_ms
        self.mono_ns += monotonic_ns

    def sleep(self, milliseconds: int) -> None:
        """Close the lid: wall and continuous time pass, monotonic time does not."""

        if milliseconds < 0:
            raise ValueError("a machine cannot sleep for negative time")
        self.wall_unix_ms += milliseconds
        self.slept_ns += milliseconds * 1_000_000

    def jump_wall(self, delta_ms: int) -> None:
        """Simulate an NTP/manual wall-clock jump in either direction."""

        target = self.wall_unix_ms + delta_ms
        if target < 0:
            raise ValueError("wall clock cannot precede Unix epoch")
        self.wall_unix_ms = target

    def restart(self) -> None:
        """Another process on the same computer: the clocks go on, its name is new."""

        self._boot_id = uuid4()

    def reboot(self, *, monotonic_ns: int = 0) -> None:
        """Start the computer anew. Only the wall clock goes on."""

        if monotonic_ns < 0:
            raise ValueError("monotonic_ns must be non-negative")
        self.mono_ns = monotonic_ns
        self.slept_ns = 0
        self._boot_id = uuid4()
        self._machine_boot = str(uuid4())


@cache
def _machine_boot() -> str:
    """Ask the system once. It gives every start of the computer a random name."""

    if sys.platform != "darwin":
        try:
            return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        except OSError:
            return ""
    name = ctypes.create_string_buffer(64)
    size = ctypes.c_size_t(len(name))
    failed = ctypes.CDLL(None).sysctlbyname(
        b"kern.bootsessionuuid", name, ctypes.byref(size), None, 0
    )
    return "" if failed else name.value.decode("ascii")


SYSTEM_CLOCK: Final[Clock] = SystemClock()
"""For whoever is built where nobody can hand them a clock, a model with a default for
instance. Everybody else is given theirs."""


def monotonic_seconds(clock: Clock) -> float:
    """The clock that nobody sets in seconds, for whoever counts in them."""

    return clock.monotonic_ns() / 1_000_000_000.0


def utc_datetime(clock: Clock) -> datetime:
    """Return a timezone-aware UTC datetime derived from ``clock``."""

    return datetime.fromtimestamp(clock.unix_ms() / 1000.0, tz=UTC)


@dataclass(frozen=True, slots=True)
class BoundedDeadline:
    """An end that nobody can put off by setting the clock back.

    What is left goes by whichever clock says less: the one on the wall, or the one that
    nobody sets. In another process only the first is left, and it never gives more than the
    whole time.
    """

    expires_at_unix_ms: int
    duration_ms: int
    created_at_unix_ms: int
    created_at_mono_ns: int
    boot_id: UUID

    def __post_init__(self) -> None:
        if self.duration_ms < 0:
            raise ValueError("duration_ms must be non-negative")
        if self.created_at_unix_ms < 0 or self.created_at_mono_ns < 0:
            raise ValueError("deadline anchors must be non-negative")
        if self.expires_at_unix_ms < self.created_at_unix_ms:
            raise ValueError("deadline expiry cannot precede creation")

    @classmethod
    def after(cls, clock: Clock, duration_ms: int) -> BoundedDeadline:
        """Create a deadline ``duration_ms`` from the supplied clock."""

        if duration_ms < 0:
            raise ValueError("duration_ms must be non-negative")
        wall = clock.unix_ms()
        return cls(
            expires_at_unix_ms=wall + duration_ms,
            duration_ms=duration_ms,
            created_at_unix_ms=wall,
            created_at_mono_ns=clock.monotonic_ns(),
            boot_id=clock.boot_id,
        )

    def remaining_ms(self, clock: Clock) -> int:
        """Return remaining lifetime, bounded under wall jumps and reboot."""

        wall_remaining = max(0, self.expires_at_unix_ms - clock.unix_ms())
        if clock.boot_id != self.boot_id:
            return min(self.duration_ms, wall_remaining)

        elapsed_ns = max(0, clock.monotonic_ns() - self.created_at_mono_ns)
        mono_remaining = max(0, self.duration_ms - elapsed_ns // 1_000_000)
        return min(wall_remaining, mono_remaining)

    def expired(self, clock: Clock) -> bool:
        """Return whether no bounded lifetime remains."""

        return self.remaining_ms(clock) == 0
