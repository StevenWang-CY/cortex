"""A daemon that only has days, for the tests of the place "Days"."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from cortex.apps.desktop_shell.views.days.model import LATEST
from cortex.libs.schemas.views import DaysView, DayView, Finding, FindingAct, Quieted
from cortex.services.presentation.day import compose_day, compose_days
from cortex.services.presentation.facts import Facts, MacLane, Reading, Stay, Stretch
from cortex.services.presentation.findings import DeepestHours, tell_hours
from cortex.services.presentation.words import MINUTE_MS, Calendar

BERLIN = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(BERLIN)
FIRST = date(2026, 12, 22)
"""The latest day there is, unless a test goes on."""

FOUND = tell_hours(DeepestHours(9, 11, on=11, of=13), CALENDAR)
KEPT = tell_hours(DeepestHours(9, 11, on=11, of=13, state="kept"), CALENDAR)


def moment(day: date, hour: int, minute: int = 0) -> int:
    """Unix milliseconds of an hour counted from that day's midnight."""

    when = datetime(day.year, day.month, day.day, hour % 24, minute, tzinfo=BERLIN)
    return round((when + timedelta(days=hour // 24)).timestamp() * 1000)


def back(*days: int) -> list[str]:
    """The dates so many days ago."""

    return [(FIRST - timedelta(days=one)).isoformat() for one in days]


@dataclass
class Daemon:
    """Has days with work from nine until some hour, and composes them as Cortex does."""

    days: dict[date, int] = field(default_factory=dict)
    finding: Finding | None = None
    quiet: tuple[int, int] | None = None
    macs: tuple[MacLane, ...] = (MacLane("here", "MacBook Pro", here=True),)
    worked_at: str = "here"
    eventful: bool = False
    """Every day has a deep hour, a stretch that was hard going, and a moment when Cortex spoke."""
    watched: bool = False
    """Others may see the screen, and what this one says is meant for them too."""

    @classmethod
    def with_days(cls, many: int, *, eventful: bool = False) -> Daemon:
        return cls({FIRST - timedelta(days=ago): 17 for ago in range(many)}, eventful=eventful)

    def _facts(self, now: int | None) -> Facts:
        stays = [
            Stay(self.worked_at, moment(day, 9), moment(day, until)) for day, until in self.days.items()
        ]
        some = list(self.days) if self.eventful else []
        return Facts(
            now=now or moment(FIRST, 17), macs=self.macs, stays=stays, hide_words=self.watched,
            readings=[Reading(moment(day, 9) + 5 * at * MINUTE_MS, 0.95) for day in some for at in range(1, 18)],
            hard=[Stretch(moment(day, 11), moment(day, 11, 27), "the same error for 27 minutes") for day in some],
            marks=[("here", moment(day, 11, 8)) for day in some],
        )

    def answer(self, before: str = LATEST, *, now: int | None = None, limit: int = 14) -> DaysView:
        return compose_days(
            self._facts(now), CALENDAR, before=before or None, limit=limit, finding=self.finding,
            quiet=self.quiet if before == LATEST else None,
        )

    def day(self, rev: int = 1, *, now: int | None = None, held: bool = False) -> DayView:
        """The document of today, as it comes once a minute."""

        view = compose_day(self._facts(now), CALENDAR, rev=rev)
        quieted = Quieted(kind="pause", title="Paused") if held else None
        return view.model_copy(update={"quieted": quieted})

    def hear(self, act: FindingAct) -> None:
        """Somebody has pressed something about the finding."""

        if act.act == "close":
            self.finding = None
        else:
            kept = act.act == "keep"
            self.finding, self.quiet = (KEPT, (9, 11)) if kept else (FOUND, None)
