"""When a break is due, for those who want to be told, and taking one.

One rule by the clock: after as many minutes of work as the person has chosen. Until
they choose, nothing is said.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from cortex.application.clock import Clock, utc_datetime
from cortex.libs.config.settings import InterventionConfig
from cortex.libs.schemas.realtime import BreathingDone, BreathingScreen
from cortex.libs.schemas.session_report import BreakRecord
from cortex.services.noticing.look import LONGEST_GAP, Look

MINUTE = 60.0
LASTS = 5 * 60
"""Seconds that a break takes: so long the breathing screen is open, and whoever is away for
as long has had one."""


class Breaks:
    """Counts the work since the last break.

    Whoever does not work for as long as a break lasts has had one, wherever they were.
    What went on while nobody looked counts neither as work nor against a break.
    """

    def __init__(self, settings: InterventionConfig) -> None:
        self._settings = settings
        self._worked = 0.0
        self._at_work: float | None = None
        self._told = False

    @property
    def worked(self) -> float:
        """Seconds of work since the last break."""

        return self._worked

    def see(self, look: Look) -> bool:
        """Whether a break is due now. It stays due until it is offered or taken."""

        if look.working:
            since = 0.0 if self._at_work is None else look.at - self._at_work
            if since >= LASTS:
                self.taken()
            elif since <= LONGEST_GAP:
                self._worked += since
            self._at_work = look.at
        return (
            self._settings.enable_focus_break_reminders
            and not self._told
            and self._worked >= self._settings.focus_break_interval_minutes * MINUTE
        )

    def offered(self) -> None:
        """They were told. Once is enough, whatever they do."""

        self._told = True

    def taken(self) -> None:
        self._worked = 0.0
        self._told = False


async def take_a_break(
    show: Callable[[BreathingScreen], Awaitable[BreathingDone]],
    clock: Clock,
) -> BreakRecord | None:
    """Open the breathing screen, and come back when it is closed. ``None`` if it never
    was open."""

    began = utc_datetime(clock)
    done = await show(BreathingScreen(duration_seconds=LASTS))
    if done.elapsed_seconds <= 0:
        return None
    return BreakRecord(
        started_at=began, duration_seconds=done.elapsed_seconds, completed=done.completed
    )
